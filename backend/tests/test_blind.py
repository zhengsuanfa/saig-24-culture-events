"""Blind tests: inputs are generated at run time from a random seed (printed for
reproduction) and were never seen during development. Expected outcomes come
from an independent oracle written here (plain set arithmetic), not from the
business code or from the shipped fixtures/expected.json."""
import os
import random
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import worker_drain

pytestmark = pytest.mark.usefixtures("sink")
V = "/api/v1"
SEED = int(os.environ.get("BLIND_SEED", random.SystemRandom().randrange(1, 10**9)))
THEMES = [("汉口里份口述史记录会", "邀请居民讲述里份生活并录制口述史", {"录音笔": 4}), ("江滩晨光速写课", "在汉口江滩写生", {"画板": 12}),
          ("吉庆街老字号寻味走读", "走读老字号并记录故事", {}), ("大智门车站影像工作坊", "拍摄老车站细节并制作作品墙", {"相机": 5})]


def variant(contact: str, rnd: random.Random) -> str:
    """Same person, different spelling (should be treated as duplicate)."""
    if "@" in contact:
        return contact.upper() if rnd.random() < .5 else f"  {contact}  "
    return rnd.choice([f"+86 {contact[:3]} {contact[3:7]} {contact[7:]}", f"{contact[:3]}-{contact[3:7]}-{contact[7:]}", f"0086{contact}"])


@pytest.mark.parametrize("round_", range(3))
def test_blind_registration_oracle(client, round_):
    rnd = random.Random(SEED + round_)
    print(f"BLIND_SEED={SEED} round={round_}")
    d = client.post(f"{V}/demo/sessions").json()
    h = {"Authorization": f"Bearer {d['token']}"}
    title, theme, equip = rnd.choice(THEMES)
    cap = rnd.randint(3, 25)
    ev = client.post(f"{V}/events", headers=h, json={
        "title": f"{title}{round_}", "theme": theme, "start_at": "2026-12-28T09:30:00+08:00", "end_at": "2026-12-28T11:30:00+08:00",
        "checkin_time": "09:10", "location": "江岸区一元路附近", "fee_cents": rnd.choice([0, 1000, 3000]), "capacity": cap,
        "budget_cents": rnd.randint(200, 2000) * 100, "equipment": equip, "owners": ["甲", "乙"]}).json()
    j = client.post(f"{V}/events/{ev['id']}/plan", json={"engine": "rules"}, headers=h).json()
    worker_drain(1)
    plan = client.get(f"{V}/events/{ev['id']}/plan", headers=h).json()["revision"]
    g = plan["plan"]["groups"]
    assert g["count"] * g["size"] >= cap  # oracle: groups always cover capacity
    if equip and any(k in ("录音笔",) for k in equip):
        assert g["count"] <= equip["录音笔"]
    assert client.post(f"{V}/events/{ev['id']}/publish", headers=h).status_code == 200
    # generate attempts: valid unique, duplicates (variants), no consent, invalid
    people = []
    for i in range(rnd.randint(cap - 2 if cap > 2 else 1, cap + 8)):
        c = f"p{round_}x{i}@blind.invalid" if rnd.random() < .5 else f"13{rnd.randint(0, 9)}{rnd.randint(10_000_000, 99_999_999)}"
        people.append(c)
    attempts = []
    for c in people:
        attempts.append(("ok", c, True))
        r = rnd.random()
        if r < .25:
            attempts.append(("dup", variant(c, rnd), True))
        elif r < .35:
            attempts.append(("noconsent", f"nc{uuid.uuid4().hex[:6]}@blind.invalid", False))
        elif r < .45:
            attempts.append(("invalid", rnd.choice(["", "12345", "abc@", "1380000"]), True))
    rnd.shuffle(attempts)
    # oracle
    seen, accepted, exp_codes = set(), 0, []
    def n(c):
        c = c.strip()
        if "@" in c:
            return c.lower()
        c = c.replace(" ", "").replace("-", "")
        for pre in ("+86", "0086"):
            if c.startswith(pre):
                c = c[len(pre):]
        return c
    for kind, c, consent in attempts:
        if kind == "invalid":
            exp_codes.append("VALIDATION")
        elif not consent:
            exp_codes.append("CONSENT_REQUIRED")
        elif n(c) in seen:
            exp_codes.append("DUPLICATE")
        elif accepted >= cap:
            exp_codes.append("FULL")
        else:
            seen.add(n(c))
            accepted += 1
            exp_codes.append("CREATED")
    got = []
    for i, (kind, c, consent) in enumerate(attempts):
        r = client.post(f"{V}/public/events/{ev['slug']}/registrations", json={"alias": f"盲测{i}", "contact": c, "consent": consent, "remind": True},
                        headers={"Idempotency-Key": uuid.uuid4().hex})
        got.append("CREATED" if r.status_code == 201 else r.json()["error"]["code"])
    assert got == exp_codes, f"seed {SEED}"
    pub = client.get(f"{V}/public/events/{ev['slug']}").json()
    assert pub["remaining"] == cap - accepted
    worker_drain(3)
    st = client.get(f"{V}/events/{ev['id']}/notifications", headers=h).json()["stats"]
    assert st["confirmation"]["unique_targets"] == accepted == st["confirmation"]["total"]
    # random check-ins → report oracle
    regs = client.get(f"{V}/events/{ev['id']}/registrations", params={"page_size": 100}, headers=h).json()["items"]
    arrive = rnd.sample(regs, rnd.randint(0, len(regs))) if regs else []
    for x in arrive:
        client.post(f"{V}/events/{ev['id']}/checkins", json={"registration_id": x["id"]}, headers=h)
    rep = client.get(f"{V}/events/{ev['id']}/report", headers=h).json()["stats"]
    assert (rep["registered"], rep["arrived"], rep["absent"]) == (accepted, len(arrive), accepted - len(arrive))
    assert rep["attendance_rate"] == (len(arrive) / accepted if accepted else None)


def test_blind_concurrency_never_oversells(client):
    rnd = random.Random(SEED * 7)
    d = client.post(f"{V}/demo/sessions").json()
    h = {"Authorization": f"Bearer {d['token']}"}
    c = client.post(f"{V}/events/{d['event_id']}/duplicate", headers=h).json()
    cap = rnd.randint(1, 12)
    n = rnd.randint(cap + 5, 60)
    client.patch(f"{V}/events/{c['id']}", json={"capacity": cap}, headers=h)
    client.post(f"{V}/events/{c['id']}/publish", headers=h)
    bar = threading.Barrier(n)

    def fire(i):
        bar.wait()
        return client.post(f"{V}/public/events/{c['slug']}/registrations", json={"alias": f"并发{i}", "contact": f"c{i}@blind.invalid", "consent": True},
                           headers={"Idempotency-Key": uuid.uuid4().hex}).status_code

    with ThreadPoolExecutor(n) as ex:
        codes = list(ex.map(fire, range(n)))
    print(f"BLIND_SEED={SEED} cap={cap} n={n}")
    assert codes.count(201) == cap and codes.count(409) == n - cap
    assert client.get(f"{V}/public/events/{c['slug']}").json()["remaining"] == 0
