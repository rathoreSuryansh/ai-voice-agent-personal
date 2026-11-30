from agent import transcript_from_report


def test_session_report_extracts_messages_and_latency():
    report = {"chat_history": {"items": [
        {"type": "message", "role": "user", "content": ["ನಮಸ್ಕಾರ"]},
        {"type": "function_call", "name": "search_properties"},
        {"type": "message", "role": "assistant", "content": ["Hello, how can I help?"], "metrics": {"e2e_latency": 0.8}},
        {"type": "message", "role": "assistant", "content": ["I found two homes."], "metrics": {"e2e_latency": 1.2}},
    ]}}
    transcript, latency = transcript_from_report(report)
    assert [line["role"] for line in transcript] == ["user", "assistant", "assistant"]
    assert transcript[0]["text"] == "ನಮಸ್ಕಾರ"
    assert latency == 1000
