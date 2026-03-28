from ic_monitor.summarizer import _extractive_summary



def test_extractive_summary_returns_bullets():
    text = (
        "The investment committee reviewed asset allocation and risk. "
        "Staff presented private equity pacing and liquidity updates. "
        "Trustees discussed manager performance and fee transparency. "
        "The committee approved a recommendation for follow-up analysis."
    )

    bullets = _extractive_summary(text, max_bullets=3)

    assert 1 <= len(bullets) <= 3
    assert any("committee" in b.lower() for b in bullets)
