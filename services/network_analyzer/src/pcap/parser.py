import enum
import socket
import struct
from pathlib import Path
from typing import BinaryIO

import dpkt
from pcap.errors import PcapParseError
from pcap.models import FlowKey, FlowRecord, ParsedCapture

from utils.logging_setup import get_logger

logger = get_logger(__name__)

PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
CLASSIC_PCAP_MAGICS: set[bytes] = {
    b"\xd4\xc3\xb2\xa1",
    b"\xa1\xb2\xc3\xd4",
    b"\x4d\x3c\xb2\xa1",
    b"\xa1\xb2\x3c\x4d",
}


class DatalinkType(enum.IntEnum):
    """DLT (datalink type) stored in the libpcap file header: it says what precedes the IP packet in each record.

    ETHERNET (1): a 14-byte Ethernet header precedes the IP packet — captures made on a physical network card.
    RAW_IP (101): the IP packet starts at byte zero — captures made on tun/VPN interfaces. The pcap file
        format always stores 101 for raw IP; 12/14 are BSD-era values that never appear in capture files.
    LINUX_SLL (113): a 16-byte Linux cooked header precedes the IP packet — captures made with `tcpdump -i any`.
    """

    ETHERNET = 1
    RAW_IP = 101
    LINUX_SLL = 113


class _FlowAccumulator:
    """Mutable per-flow bookkeeping the parser folds into one FlowRecord: byte counters plus the TCP-only
    retransmission, zero-window and handshake state."""

    def __init__(self, flow_key: FlowKey) -> None:
        """Start with empty counters, no recorded handshake and no sent byte ranges."""
        self.flow_key = flow_key
        self.total_frame_bytes = 0
        self.payload_bytes = 0
        self.retransmission_count = 0
        self.zero_window_event_count = 0
        self.reset_count = 0
        self.handshake_rtt: float | None = None
        self._syn_timestamp: float | None = None
        self._sent_ranges: dict[str, list[tuple[int, int]]] = {}

    def add_tcp_segment(self, timestamp: float, segment: dpkt.tcp.TCP, frame_length: int, source_ip: str) -> None:
        self.total_frame_bytes += frame_length
        self.payload_bytes += len(segment.data)

        is_syn = bool(segment.flags & dpkt.tcp.TH_SYN)
        is_ack = bool(segment.flags & dpkt.tcp.TH_ACK)
        is_rst = bool(segment.flags & dpkt.tcp.TH_RST)
        is_fin = bool(segment.flags & dpkt.tcp.TH_FIN)

        if is_syn and not is_ack:
            if self._syn_timestamp is None:
                self._syn_timestamp = timestamp
        elif is_syn and is_ack:
            if self._syn_timestamp is not None and self.handshake_rtt is None:
                rtt = timestamp - self._syn_timestamp
                if rtt >= 0:
                    self.handshake_rtt = rtt

        if is_rst:
            self.reset_count += 1
            return

        if segment.win == 0:
            self.zero_window_event_count += 1

        seq_span = len(segment.data) + (1 if is_syn else 0) + (1 if is_fin else 0)
        if seq_span > 0:
            direction = f"{source_ip}:{segment.sport}"
            self._record_sent_range(direction, segment.seq, segment.seq + seq_span)

    def _record_sent_range(self, direction: str, start: int, end: int) -> None:
        ranges = self._sent_ranges.setdefault(direction, [])
        if any(start < prev_end and end > prev_start for prev_start, prev_end in ranges):
            self.retransmission_count += 1

        merged: list[tuple[int, int]] = []
        new_start, new_end = start, end
        inserted = False
        for prev_start, prev_end in ranges:
            if prev_end < new_start:
                merged.append((prev_start, prev_end))
            elif prev_start > new_end:
                if not inserted:
                    merged.append((new_start, new_end))
                    inserted = True
                merged.append((prev_start, prev_end))
            else:
                new_start = min(new_start, prev_start)
                new_end = max(new_end, prev_end)
        if not inserted:
            merged.append((new_start, new_end))
        self._sent_ranges[direction] = merged

    def add_udp_datagram(self, datagram: dpkt.udp.UDP, frame_length: int) -> None:
        self.total_frame_bytes += frame_length
        self.payload_bytes += len(datagram.data)

    def record(self) -> FlowRecord:
        """Freeze the bookkeeping into the flow's immutable record."""
        return FlowRecord(
            flow_key=self.flow_key,
            total_frame_bytes=self.total_frame_bytes,
            payload_bytes=self.payload_bytes,
            retransmission_count=self.retransmission_count,
            zero_window_event_count=self.zero_window_event_count,
            reset_count=self.reset_count,
            handshake_rtt=self.handshake_rtt,
        )


class PcapParser:
    """Parses pcap/pcapng captures into per-flow records using dpkt (no external tools)."""

    DISSECTION_ERRORS: tuple[type[Exception], ...] = (dpkt.UnpackError, struct.error, IndexError)

    def parse(self, pcap_path: Path) -> ParsedCapture:
        """Dissect a capture into one record per TCP/UDP flow, plus the non-flow byte total.

        Flows are keyed by their canonical five-tuple, so both directions of a flow and both
        protocols on the same four-tuple are handled. Non-flow traffic (ARP, ICMP, ...) only
        counts its frame bytes. Individually malformed packets are skipped and counted; an
        unreadable file raises PcapParseError.
        """
        try:
            capture = self._parse(pcap_path)
        except OSError as error:
            raise PcapParseError(f"cannot read {pcap_path}: {error}") from error
        if capture.malformed_packet_count:
            logger.warning("%s: skipped %d malformed packet(s).", pcap_path.name, capture.malformed_packet_count)
        return capture

    def _parse(self, pcap_path: Path) -> ParsedCapture:
        flows: dict[FlowKey, _FlowAccumulator] = {}
        other_frame_bytes = 0
        malformed_packet_count = 0

        with pcap_path.open("rb") as handle:
            reader, datalink = self._open_reader(handle, pcap_path)
            try:
                for timestamp, raw_frame in reader:
                    frame_length = len(raw_frame)
                    try:
                        dissected = self._dissect_transport(raw_frame, datalink)
                    except self.DISSECTION_ERRORS:
                        malformed_packet_count += 1
                        continue

                    if dissected is None:
                        other_frame_bytes += frame_length
                        continue

                    protocol, src_ip, dst_ip, transport = dissected
                    flow_key = FlowKey.from_packet(protocol, src_ip, transport.sport, dst_ip, transport.dport)
                    accumulator = flows.setdefault(flow_key, _FlowAccumulator(flow_key))
                    if isinstance(transport, dpkt.tcp.TCP):
                        accumulator.add_tcp_segment(float(timestamp), transport, frame_length, src_ip)
                    else:
                        accumulator.add_udp_datagram(transport, frame_length)
            except (dpkt.UnpackError, ValueError, struct.error) as error:
                raise PcapParseError(f"corrupt capture stream in {pcap_path}: {error}") from error

        frozen_flows = tuple(acc.record() for acc in flows.values())
        return ParsedCapture(
            flows=frozen_flows,
            other_frame_bytes=other_frame_bytes,
            malformed_packet_count=malformed_packet_count,
        )

    def _open_reader(
        self, handle: BinaryIO, pcap_path: Path
    ) -> tuple[dpkt.pcap.Reader | dpkt.pcapng.Reader, DatalinkType]:
        magic = handle.read(4)
        handle.seek(0)
        try:
            if magic == PCAPNG_MAGIC:
                reader: dpkt.pcap.Reader | dpkt.pcapng.Reader = dpkt.pcapng.Reader(handle)
                raw_datalink = reader.datalink()
            elif magic in CLASSIC_PCAP_MAGICS:
                reader = dpkt.pcap.Reader(handle)
                raw_datalink = reader.datalink()
            else:
                raise PcapParseError(f"unrecognized capture magic in {pcap_path}")
        except (dpkt.UnpackError, ValueError, struct.error, IndexError) as error:
            raise PcapParseError(f"invalid capture header in {pcap_path}: {error}") from error

        try:
            datalink = DatalinkType(raw_datalink)
        except ValueError as error:
            raise PcapParseError(f"unsupported datalink type {raw_datalink} in {pcap_path}") from error

        return reader, datalink

    def _dissect_transport(
        self, raw_frame: bytes, datalink: DatalinkType
    ) -> tuple[str, str, str, dpkt.tcp.TCP | dpkt.udp.UDP] | None:
        ip_packet = self._extract_ip_packet(raw_frame, datalink)
        if ip_packet is None:
            return None

        if isinstance(ip_packet, dpkt.ip.IP):
            src_ip = socket.inet_ntop(socket.AF_INET, ip_packet.src)
            dst_ip = socket.inet_ntop(socket.AF_INET, ip_packet.dst)
            protocol_num = ip_packet.p
        else:
            src_ip = socket.inet_ntop(socket.AF_INET6, ip_packet.src)
            dst_ip = socket.inet_ntop(socket.AF_INET6, ip_packet.dst)
            protocol_num = ip_packet.nxt

        if protocol_num == dpkt.ip.IP_PROTO_TCP:
            segment = (
                ip_packet.data
                if isinstance(ip_packet.data, dpkt.tcp.TCP)
                else dpkt.tcp.TCP(bytes(ip_packet.data))
            )
            return "TCP", src_ip, dst_ip, segment

        if protocol_num == dpkt.ip.IP_PROTO_UDP:
            datagram = (
                ip_packet.data
                if isinstance(ip_packet.data, dpkt.udp.UDP)
                else dpkt.udp.UDP(bytes(ip_packet.data))
            )
            return "UDP", src_ip, dst_ip, datagram

        return None

    def _extract_ip_packet(
        self, raw_frame: bytes, datalink: DatalinkType
    ) -> dpkt.ip.IP | dpkt.ip6.IP6 | None:
        if datalink == DatalinkType.ETHERNET:
            eth = dpkt.ethernet.Ethernet(raw_frame)
            if isinstance(eth.data, (dpkt.ip.IP, dpkt.ip6.IP6)):
                return eth.data
            return None

        if datalink == DatalinkType.LINUX_SLL:
            sll = dpkt.sll.SLL(raw_frame)
            if isinstance(sll.data, (dpkt.ip.IP, dpkt.ip6.IP6)):
                return sll.data
            return None

        if not raw_frame:
            raise dpkt.NeedData("empty raw IP frame")
        version = raw_frame[0] >> 4
        if version == 4:
            return dpkt.ip.IP(raw_frame)
        if version == 6:
            return dpkt.ip6.IP6(raw_frame)
        raise dpkt.UnpackError(f"unsupported IP version: {version}")