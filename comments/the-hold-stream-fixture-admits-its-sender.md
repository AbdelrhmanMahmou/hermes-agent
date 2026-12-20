# The hold-stream fixture admits its sender

- commit: (this commit)
- date: 2026-12-21

`tests/gateway/test_hold_stream_delivery.py` was 5 failed / 2 passed on this branch and green on the
upstream base. The failure looked like a delivery bug, and it was not one: the turn never ran with
tools.

    assert result["final_response"] == REWRITE
    E   assert 'Fake summary...conversation.' == 'Here is the ...ep them safe.'

Two probes, both in the test's own process:

    REQ kind=aux tools=0 model=fake-model          # the only model request the fake server saw
    PROBE2 role='blocked' platform='telegram' enabled=[]

The turn resolved to **blocked**, so its toolset was empty, so the request carried no `tools` at all.
`tests/fakes/fake_llm_provider.py` answers a request without tools as an auxiliary call (title
generation, compression summaries), which is where `Fake summary of the earlier conversation.` comes
from — and that reply was what the runner returned as the final response.

`gateway/guest_tier.py:72` is the rule:

    return GUEST if authorized else BLOCKED

and `authorized` is the source's own `role_authorized`. The fixture built its `SessionSource` without
it, so a sender the gate had admitted was treated as one it had not. The fixture now sets
`role_authorized=True`, which is the state a sender reaches after the gate admits it; no assertion
changed.

Not proven by bisect: `git bisect` over the branch reported the tip as "first bad", and two
checkouts contradicted each other (`42c83d75` green, the older `c26f7908` red), so the commit search
was abandoned rather than trusted — the probes above are what identified the cause.

`tests/gateway/test_hold_stream_delivery.py`: 5 failed -> **7 passed**.
