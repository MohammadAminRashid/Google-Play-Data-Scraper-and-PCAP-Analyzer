import socket
from pathlib import Path

import dpkt
import pytest
from pcap.errors import PcapParseError
from pcap.parser import PcapParser

from tests.builders import (
    CLIENT_IP,
    CLIENT_PORT,
    SERVER_IP,
    SERVER_PORT,
    arp_packet,
    handshake_packets,
    malformed_packet_bytes,
    pcapng_enhanced_packet_block,
    pcapng_interface_description_block,
    pcapng_section_header_block,
    tcp_packet,
    truncated_record_pcap_bytes,
    udp_packet,
    write_pcap,
)


def _raw_ipv4_tcp_packet(
    source_ip: str,
    destination_ip: str,
    source_port: int,
    destination_port: int,
    *,
    flags: int,
    sequence_number: int = 0,
    acknowledgment_number: int = 0,
    payload: bytes = b"",
) -> bytes:
    tcp = dpkt.tcp.TCP(
        sport=source_port,
        dport=destination_port,
        seq=sequence_number,
        ack=acknowledgment_number,
        flags=flags,
        win=65535,
        data=payload,
    )
    ip = dpkt.ip.IP(
        src=socket.inet_aton(source_ip),
        dst=socket.inet_aton(destination_ip),
        p=dpkt.ip.IP_PROTO_TCP,
        ttl=64,
        data=tcp,
    )
    ip.len = 20 + len(bytes(tcp))
    return bytes(ip)


def test_parses_tcp_handshake_retransmissions_zero_window_and_rst(tmp_path: Path):
    pcap_path = tmp_path / "tcp_events.pcap"
    packets = handshake_packets()
    packets.extend(
        [
            # Retransmission of the 100-byte payload at seq 101
            (
                1.15,
                tcp_packet(
                    CLIENT_IP,
                    SERVER_IP,
                    CLIENT_PORT,
                    SERVER_PORT,
                    flags=dpkt.tcp.TH_ACK,
                    sequence_number=101,
                    acknowledgment_number=301,
                    payload=b"x" * 100,
                ),
            ),
            # Zero-window advertisement from client
            (
                1.20,
                tcp_packet(
                    CLIENT_IP,
                    SERVER_IP,
                    CLIENT_PORT,
                    SERVER_PORT,
                    flags=dpkt.tcp.TH_ACK,
                    sequence_number=201,
                    acknowledgment_number=301,
                    window_size=0,
                ),
            ),
            # TCP RST drop (its win=0 must not inflate zero-window count)
            (
                1.25,
                tcp_packet(
                    SERVER_IP,
                    CLIENT_IP,
                    SERVER_PORT,
                    CLIENT_PORT,
                    flags=dpkt.tcp.TH_RST,
                    sequence_number=301,
                    window_size=0,
                ),
            ),
        ]
    )
    write_pcap(pcap_path, packets)

    parsed = PcapParser().parse(pcap_path)

    assert len(parsed.flows) == 1
    flow = parsed.flows[0]
    assert flow.handshake_rtt == pytest.approx(0.05)
    assert flow.retransmission_count == 1
    assert flow.zero_window_event_count == 1
    assert flow.reset_count == 1
    assert flow.payload_bytes == 200
    assert parsed.other_frame_bytes == 0
    assert parsed.malformed_packet_count == 0


def test_distinguishes_out_of_order_segments_from_retransmissions(tmp_path: Path):
    pcap_path = tmp_path / "out_of_order.pcap"
    packets = [
        (
            1.0,
            tcp_packet(
                CLIENT_IP,
                SERVER_IP,
                CLIENT_PORT,
                SERVER_PORT,
                flags=dpkt.tcp.TH_ACK,
                sequence_number=200,
                payload=b"b" * 50,
            ),
        ),
        (
            1.01,
            tcp_packet(
                CLIENT_IP,
                SERVER_IP,
                CLIENT_PORT,
                SERVER_PORT,
                flags=dpkt.tcp.TH_ACK,
                sequence_number=100,
                payload=b"a" * 100,
            ),
        ),
    ]
    write_pcap(pcap_path, packets)

    parsed = PcapParser().parse(pcap_path)

    assert parsed.flows[0].retransmission_count == 0
    assert parsed.flows[0].payload_bytes == 150


def test_parses_udp_flows_non_ip_frames_and_counts_malformed_packets(tmp_path: Path):
    pcap_path = tmp_path / "mixed.pcap"
    udp_frame = udp_packet(CLIENT_IP, SERVER_IP, CLIENT_PORT, 443, payload=b"hello")
    arp_frame = arp_packet()
    packets = [
        (1.0, udp_frame),
        (1.1, arp_frame),
        (1.2, malformed_packet_bytes()),
    ]
    write_pcap(pcap_path, packets)

    parsed = PcapParser().parse(pcap_path)

    assert len(parsed.flows) == 1
    assert parsed.flows[0].flow_key.protocol == "UDP"
    assert parsed.flows[0].total_frame_bytes == len(udp_frame)
    assert parsed.flows[0].payload_bytes == 5
    assert parsed.flows[0].handshake_rtt is None
    assert parsed.other_frame_bytes == len(arp_frame)
    assert parsed.malformed_packet_count == 1


def test_parses_raw_ip_captures_such_as_android_pcapdroid_vpn(tmp_path: Path):
    pcap_path = tmp_path / "android_vpn.pcap"
    syn = (
        2.0,
        _raw_ipv4_tcp_packet(CLIENT_IP, SERVER_IP, CLIENT_PORT, SERVER_PORT, flags=dpkt.tcp.TH_SYN, sequence_number=10),
    )
    syn_ack = (
        2.08,
        _raw_ipv4_tcp_packet(
            SERVER_IP,
            CLIENT_IP,
            SERVER_PORT,
            CLIENT_PORT,
            flags=dpkt.tcp.TH_SYN | dpkt.tcp.TH_ACK,
            sequence_number=50,
            acknowledgment_number=11,
        ),
    )
    write_pcap(pcap_path, [syn, syn_ack], linktype=dpkt.pcap.DLT_RAW)

    parsed = PcapParser().parse(pcap_path)

    assert len(parsed.flows) == 1
    assert parsed.flows[0].handshake_rtt == pytest.approx(0.08)


def test_parses_pcapng_captures(tmp_path: Path):
    pcapng_path = tmp_path / "capture.pcapng"
    blocks = b"".join(
        [
            pcapng_section_header_block(),
            pcapng_interface_description_block(dpkt.pcap.DLT_EN10MB),
            *[pcapng_enhanced_packet_block(ts, pkt) for ts, pkt in handshake_packets()],
        ]
    )
    pcapng_path.write_bytes(blocks)

    parsed = PcapParser().parse(pcapng_path)

    assert len(parsed.flows) == 1
    assert parsed.flows[0].handshake_rtt == pytest.approx(0.05)
    assert parsed.flows[0].total_frame_bytes == 262
    assert parsed.flows[0].payload_bytes == 100


def test_raises_pcap_parse_error_on_truncated_or_missing_file(tmp_path: Path):
    broken = tmp_path / "broken.pcap"
    broken.write_bytes(truncated_record_pcap_bytes())

    with pytest.raises(PcapParseError):
        PcapParser().parse(broken)

    with pytest.raises(PcapParseError):
        PcapParser().parse(tmp_path / "does_not_exist.pcap")