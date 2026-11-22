import pytest
from metrics.aggregator import PcapMetricsAggregator
from pcap.models import FlowKey, FlowRecord, ParsedCapture


def test_aggregates_multiple_flows_and_computes_overhead_ratio_in_unit_interval():
    tcp_flow = FlowRecord(
        flow_key=FlowKey.from_packet("TCP", "10.0.0.2", 51000, "185.10.10.1", 443),
        total_frame_bytes=1000,
        payload_bytes=700,
        retransmission_count=2,
        zero_window_event_count=1,
        reset_count=3,
        handshake_rtt=0.04,
    )
    udp_flow = FlowRecord(
        flow_key=FlowKey.from_packet("UDP", "10.0.0.2", 52000, "185.10.10.2", 8443),
        total_frame_bytes=400,
        payload_bytes=300,
        handshake_rtt=0.06,
    )
    capture = ParsedCapture(flows=(tcp_flow, udp_flow), other_frame_bytes=100, malformed_packet_count=0)

    metrics = PcapMetricsAggregator().aggregate(capture)

    assert metrics.handshake_rtt_avg == pytest.approx(0.05)
    assert metrics.retransmission_count == 2
    assert metrics.zero_window_event_count == 1
    assert metrics.tcp_reset_drops == 3
    assert metrics.total_transferred_bytes == 1500
    assert metrics.total_payload_bytes == 1000
    assert metrics.overhead_ratio == pytest.approx(500 / 1500)
    assert 0.0 <= metrics.overhead_ratio <= 1.0
    assert metrics.dominant_server_port == 443


def test_returns_none_optional_metrics_when_capture_has_no_packets():
    empty_capture = ParsedCapture(flows=(), other_frame_bytes=0, malformed_packet_count=2)

    metrics = PcapMetricsAggregator().aggregate(empty_capture)

    assert metrics.handshake_rtt_avg is None
    assert metrics.retransmission_count == 0
    assert metrics.zero_window_event_count == 0
    assert metrics.tcp_reset_drops == 0
    assert metrics.total_transferred_bytes == 0
    assert metrics.total_payload_bytes == 0
    assert metrics.overhead_ratio is None
    assert metrics.dominant_server_port is None