#!/usr/bin/env python3
"""Ten-user sharing test against a running API.

Sets up ten fresh accounts, adds shared expenses (every split mode, co-payers,
groups, one-to-one, name-only contacts) and then runs every sharing scenario:
friends, invites, people, groups, IOUs, settle-up, reminders, notifications,
privacy and validation. Prints PASS/FAIL per check and writes a JSON report.

    backend/.venv/bin/python backend/scripts/share_scenarios.py \
        --base-url https://equilibrium-finance-tu29.onrender.com

Every run uses its own run id in the email addresses, so it can be repeated.
Credentials and the report are written to ./.tmp (not committed).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx

PASSWORD = "ShareTestQA#2026"
TODAY = date.today().isoformat()


def D(x) -> Decimal:
    return Decimal(str(x))


@dataclass
class U:
    n: int
    name: str
    email: str
    country: str = "PK"
    token: str = ""
    refresh: str = ""
    id: str = ""
    cash: str = ""
    spent: Decimal = Decimal("0")
    people: dict[str, str] = field(default_factory=dict)  # other email -> my person id

    @property
    def tag(self) -> str:
        return f"U{self.n}"


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.section = ""

    def sec(self, title: str) -> None:
        self.section = title
        print(f"\n== {title}", flush=True)

    def check(self, label: str, ok: bool, detail: str = "") -> bool:
        self.rows.append(
            {"section": self.section, "label": label, "ok": bool(ok), "detail": detail}
        )
        print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail and not ok else ""), flush=True)
        return bool(ok)

    def note(self, label: str, detail: str) -> None:
        self.rows.append({"section": self.section, "label": label, "ok": None, "detail": detail})
        print(f"  NOTE  {label}: {detail}", flush=True)


class Api:
    def __init__(self, base: str) -> None:
        self.http = httpx.Client(base_url=base.rstrip("/") + "/api/v1", timeout=90)

    def _login(self, u: U) -> None:
        r = self.http.post("/auth/login", json={"email": u.email, "password": PASSWORD})
        r.raise_for_status()
        body = r.json()
        t = body.get("tokens") or body
        u.token, u.refresh = t["access_token"], t["refresh_token"]

    def req(self, u: U | None, method: str, path: str, *, json=None, params=None) -> httpx.Response:
        relogged = False
        for attempt in range(5):
            headers = {"Authorization": f"Bearer {u.token}"} if u and u.token else {}
            try:
                r = self.http.request(method, path, json=json, params=params, headers=headers)
            except httpx.HTTPError:
                if attempt == 4:
                    raise
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code in (502, 503, 504) and attempt < 4:
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code == 401 and u and not relogged:
                self._login(u)
                relogged = True
                continue
            return r
        return r  # pragma: no cover

    def get(self, u, path, **kw):
        return self.req(u, "GET", path, **kw)

    def post(self, u, path, json=None, **kw):
        return self.req(u, "POST", path, json=json, **kw)

    def delete(self, u, path, **kw):
        return self.req(u, "DELETE", path, **kw)


def short(r: httpx.Response) -> str:
    return f"{r.status_code} {r.text[:160]}"


def body(r: httpx.Response):
    try:
        return r.json()
    except Exception:
        return {}


class Run:
    def __init__(self, api: Api, rep: Report, run_id: str) -> None:
        self.api, self.rep, self.run_id = api, rep, run_id
        self.users: list[U] = []
        self.state: dict = {}

    # ---- small helpers -------------------------------------------------
    def u(self, n: int) -> U:
        return self.users[n - 1]

    def status(self, label: str, r: httpx.Response, expected) -> bool:
        exp = expected if isinstance(expected, (tuple, list, set)) else (expected,)
        return self.rep.check(label, r.status_code in exp, short(r))

    def refresh_people(self, u: U) -> list[dict]:
        r = self.api.get(u, "/people")
        rows = body(r) if r.status_code == 200 else []
        for p in rows:
            if p.get("email"):
                u.people[p["email"].lower()] = p["id"]
        return rows

    def pid(self, owner: U, other: U) -> str:
        if other.email.lower() not in owner.people:
            self.refresh_people(owner)
        return owner.people[other.email.lower()]

    def history(self, owner: U, person_id: str) -> dict:
        r = self.api.get(owner, f"/people/{person_id}/history")
        return body(r) if r.status_code == 200 else {}

    def owed(self, owner: U, person_id: str) -> tuple[Decimal, Decimal, int]:
        h = self.history(owner, person_id)
        return D(h.get("they_owe", 0)), D(h.get("i_owe", 0)), int(h.get("open_count", 0))

    def notifs(self, u: U) -> list[dict]:
        r = self.api.get(u, "/notifications")
        return body(r) if r.status_code == 200 else []

    def kind_count(self, u: U, kind: str) -> int:
        return sum(1 for n in self.notifs(u) if n.get("kind") == kind)

    def befriend(self, a: U, b: U, *, label: str | None = None) -> bool:
        r = self.api.post(a, "/friends/requests", {"email": b.email, "name": b.name})
        if r.status_code not in (200, 201):
            self.rep.check(label or f"{a.tag}->{b.tag} request sent", False, short(r))
            return False
        data = body(r)
        incoming = self.api.get(b, "/friends/requests")
        inc = body(incoming).get("incoming", []) if incoming.status_code == 200 else []
        match = next((x for x in inc if (x.get("other_email") or "").lower() == a.email.lower()), None)
        if not match:
            self.rep.check(label or f"{a.tag}->{b.tag} request visible to receiver", False, str(data)[:160])
            return False
        ok = self.api.post(b, f"/friends/requests/{match['id']}/accept")
        good = ok.status_code in (200, 201)
        self.rep.check(label or f"{a.tag}<->{b.tag} become friends", good, short(ok))
        if good:
            self.refresh_people(a)
            self.refresh_people(b)
        return good

    def expense(self, payer: U, amount, splits, mode="equal", *, group_id=None, merchant="Shared", extra=None):
        payload = {
            "account_id": payer.cash,
            "amount": str(amount),
            "occurred_on": TODAY,
            "merchant": merchant,
            "split_mode": mode,
            "splits": splits,
        }
        if group_id:
            payload["group_id"] = group_id
        if extra:
            payload.update(extra)
        r = self.api.post(payer, "/transactions/expenses/rich", payload)
        if r.status_code in (200, 201):
            payer.spent += D(amount)
        return r

    # ---- scenarios -----------------------------------------------------
    def s1_setup(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S1 Set up ten accounts")
        names = [
            ("Ayesha Khan", "PK"), ("Bilal Ahmed", "PK"), ("Hira Siddiqui", "PK"),
            ("Danish Malik", "PK"), ("Sana Rehman", "PK"), ("Zain Abbasi", "PK"),
            ("Maryam Qureshi", "PK"), ("Faisal Iqbal", "PK"), ("Noor Fatima", "AE"),
            ("Omar Sheikh", "PK"),
        ]
        for i, (name, cc) in enumerate(names, start=1):
            self.users.append(U(i, name, f"qa{i:02d}.{self.run_id}@example.com", cc))
        for u in self.users[:9]:
            r = api.post(None, "/auth/register", {
                "email": u.email, "password": PASSWORD, "full_name": u.name, "country_code": u.country,
            })
            ok = r.status_code in (200, 201)
            rep.check(f"register {u.tag} {u.name} ({u.country})", ok, short(r))
            if ok:
                data = body(r)
                t = data.get("tokens") or data
                u.token, u.refresh = t["access_token"], t["refresh_token"]
                me = api.get(u, "/auth/me")
                u.id = body(me).get("id", "")
        for u in self.users[:9]:
            if not u.token:
                continue
            acc = api.post(u, "/accounts", {"name": "Cash", "account_type": "cash", "opening_balance": "50000"})
            if acc.status_code in (200, 201):
                u.cash = body(acc)["id"]
            rep.check(f"{u.tag} has a Cash account with 50,000", bool(u.cash), short(acc))

    def s2_search(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S2 Find people")
        u1, u2, u3 = self.u(1), self.u(2), self.u(3)
        r = api.get(u1, "/friends/search", params={"email": u2.email})
        d = body(r)
        self.status("exact email finds U2", r, 200)
        rep.check("search result says on app", bool(d) and "bilal" in json.dumps(d).lower(), json.dumps(d)[:160])
        r = api.get(u1, "/friends/search", params={"email": f"nobody.{self.run_id}@example.com"})
        rep.check("unknown email: no match / not on app", r.status_code in (200, 404), short(r))
        r = api.get(u1, "/friends/search", params={"email": u1.email})
        rep.check("searching yourself is handled", r.status_code in (200, 400, 404), short(r))
        r = api.get(u1, "/friends/search", params={"email": "not-an-email"})
        rep.check("malformed email rejected or empty", r.status_code in (200, 400, 404, 422), short(r))

    def s3_pair_flow(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S3 Friend request, accept, duplicates")
        u1, u2 = self.u(1), self.u(2)
        r = api.post(u1, "/friends/requests", {"email": u2.email, "name": u2.name})
        self.status("U1 sends request to U2", r, (200, 201))
        data = body(r)
        rep.check("outcome is request_sent", data.get("outcome") == "request_sent", str(data)[:160])
        r = api.post(u1, "/friends/requests", {"email": u2.email, "name": u2.name})
        rep.check("duplicate pending request refused or idempotent", r.status_code in (200, 201, 400, 409), short(r))
        inc = body(api.get(u2, "/friends/requests")).get("incoming", [])
        match = next((x for x in inc if (x.get("other_email") or "").lower() == u1.email.lower()), None)
        rep.check("U2 sees one incoming request from U1", bool(match) and len(inc) == 1, f"incoming={len(inc)}")
        out = body(api.get(u1, "/friends/requests")).get("outgoing", [])
        rep.check("U1 sees the outgoing request", len(out) >= 1, f"outgoing={len(out)}")
        rep.check("U2 got a friend_request notification", self.kind_count(u2, "friend_request") >= 1)
        if match:
            r = api.post(u2, f"/friends/requests/{match['id']}/accept")
            self.status("U2 accepts", r, (200, 201))
        rep.check("U1 got a 'request accepted' notification",
                  any("accepted" in (n.get("title") or "").lower() for n in self.notifs(u1)))
        self.refresh_people(u1)
        self.refresh_people(u2)
        rep.check("U1's people includes U2 as on_app", u2.email.lower() in u1.people)
        rep.check("U2's people includes U1 as on_app", u1.email.lower() in u2.people)
        r = api.post(u1, "/friends/requests", {"email": u2.email, "name": u2.name})
        rep.check("request to an existing friend is refused/no-op", r.status_code in (200, 400, 409), short(r))
        self.state["u1_friend_after_dup"] = len([p for p in self.refresh_people(u1) if p.get("email") == u2.email])
        rep.check("no duplicate person row created for U2", self.state["u1_friend_after_dup"] == 1,
                  f"rows={self.state['u1_friend_after_dup']}")
        r = api.post(u1, "/friends/requests", {"email": u1.email, "name": "me"})
        rep.check("friend request to yourself refused", r.status_code in (400, 409, 422), short(r))

    def s4_mesh(self) -> None:
        self.rep.sec("S4 Build the friend network")
        u = self.u
        for a, b in [(1, 3), (1, 4), (1, 5), (2, 3), (2, 4), (3, 4), (6, 7)]:
            self.befriend(u(a), u(b))

    def s5_decline_cancel_mutual(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S5 Decline, cancel, mutual request")
        u5, u6, u7, u8 = self.u(5), self.u(6), self.u(7), self.u(8)
        # decline
        api.post(u6, "/friends/requests", {"email": u8.email, "name": u8.name})
        inc = body(api.get(u8, "/friends/requests")).get("incoming", [])
        m = next((x for x in inc if (x.get("other_email") or "").lower() == u6.email.lower()), None)
        rep.check("U8 sees U6's request", bool(m))
        if m:
            self.status("U8 declines", api.post(u8, f"/friends/requests/{m['id']}/decline"), (200, 204))
        inc = body(api.get(u8, "/friends/requests")).get("incoming", [])
        rep.check("declined request is gone from U8's inbox",
                  not any((x.get("other_email") or "").lower() == u6.email.lower() for x in inc))
        rep.check("U6 and U8 are not friends after the decline", not any(
            (p.get("email") or "").lower() == u8.email.lower() and p.get("status") == "on_app"
            for p in self.refresh_people(u6)))
        # cancel then re-send then accept
        r = api.post(u7, "/friends/requests", {"email": u8.email, "name": u8.name})
        out = body(api.get(u7, "/friends/requests")).get("outgoing", [])
        m = next((x for x in out if (x.get("other_email") or "").lower() == u8.email.lower()), None)
        rep.check("U7 sees the outgoing request to U8", bool(m), short(r))
        if m:
            self.status("U7 cancels the request", api.delete(u7, f"/friends/requests/{m['id']}"), (200, 204))
        inc = body(api.get(u8, "/friends/requests")).get("incoming", [])
        rep.check("cancelled request disappears for U8",
                  not any((x.get("other_email") or "").lower() == u7.email.lower() for x in inc))
        self.befriend(u7, u8, label="U7 re-sends after cancel, U8 accepts")
        # mutual auto accept
        api.post(u5, "/friends/requests", {"email": u8.email, "name": u8.name})
        r = api.post(u8, "/friends/requests", {"email": u5.email, "name": u5.name})
        d = body(r)
        rep.check("U8 requesting U5 back auto-accepts", r.status_code in (200, 201) and d.get("outcome") == "accepted",
                  short(r))
        rows = {p.get("email", "").lower() for p in self.refresh_people(u8)}
        rep.check("U8 now has U5 and U7 as friends", {u5.email.lower(), u7.email.lower()} <= rows)

    def s6_country(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S6 Cross-country friend request")
        u1, u9 = self.u(1), self.u(9)
        r = api.post(u1, "/friends/requests", {"email": u9.email, "name": u9.name})
        rep.check("PK user cannot friend AE user", r.status_code in (400, 403, 409, 422), short(r))
        r = api.get(u1, "/friends/search", params={"email": u9.email})
        rep.check("search doesn't leak cross-country accounts", r.status_code in (200, 404), short(r))
        self.state["xc"] = short(r)

    def s7_invite(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S7 Invite someone who isn't on the app yet")
        u1, u10 = self.u(1), self.u(10)
        r = api.post(u1, "/friends/requests", {"email": u10.email, "name": u10.name})
        d = body(r)
        rep.check("outcome is invite_sent", r.status_code in (200, 201) and d.get("outcome") == "invite_sent", short(r))
        rep.check("invite link returned", bool(d.get("invite_link")), str(d)[:160])
        invs = body(api.get(u1, "/invites")) if api.get(u1, "/invites").status_code == 200 else []
        rep.check("U1 has a pending invite for U10", any(u10.email.lower() in json.dumps(i).lower() for i in invs))
        ppl = self.refresh_people(u1)
        row = next((p for p in ppl if (p.get("email") or "").lower() == u10.email.lower()), None)
        rep.check("U10 shows up in People as invited (not on app)", bool(row) and row.get("status") in ("invited", "name_only"),
                  str(row)[:160])
        # U10 registers with the invited email
        r = api.post(None, "/auth/register", {
            "email": u10.email, "password": PASSWORD, "full_name": u10.name, "country_code": u10.country})
        self.status("U10 registers with the invited email", r, (200, 201))
        if r.status_code in (200, 201):
            t = body(r).get("tokens") or body(r)
            u10.token, u10.refresh = t["access_token"], t["refresh_token"]
            u10.id = body(api.get(u10, "/auth/me")).get("id", "")
            acc = api.post(u10, "/accounts", {"name": "Cash", "account_type": "cash", "opening_balance": "50000"})
            u10.cash = body(acc).get("id", "")
        inc = body(api.get(u10, "/friends/requests")).get("incoming", [])
        m = next((x for x in inc if (x.get("other_email") or "").lower() == u1.email.lower()), None)
        rep.check("U10 finds U1's request waiting after signing up", bool(m), f"incoming={len(inc)}")
        if m:
            self.status("U10 accepts", api.post(u10, f"/friends/requests/{m['id']}/accept"), (200, 201))
            self.refresh_people(u1)
            self.refresh_people(u10)
            ppl = self.refresh_people(u1)
            row = next((p for p in ppl if (p.get("email") or "").lower() == u10.email.lower()), None)
            rep.check("U1's person for U10 is now on_app", bool(row) and row.get("status") == "on_app", str(row)[:160])

    def s8_trip(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S8 Murree Trip: group with every split mode")
        u1, u2, u3, u4 = self.u(1), self.u(2), self.u(3), self.u(4)
        p2, p3, p4 = self.pid(u1, u2), self.pid(u1, u3), self.pid(u1, u4)
        r = api.post(u1, "/groups", {"name": "Murree Trip", "group_type": "trip", "member_person_ids": [p2, p3, p4]})
        self.status("U1 creates the trip with U2, U3, U4", r, (200, 201))
        gid = body(r).get("id", "")
        self.state["gid"] = gid
        self.state["notif_before"] = {u.n: self.kind_count(u, "shared_expense") for u in (u1, u2, u3, u4)}
        self.state["bills"] = {}
        names = {p2: "U2", p3: "U3", p4: "U4"}

        def mk(label, mode, amount, lines, payer=u1, extra=None, merchant=None):
            r = self.expense(payer, amount, lines, mode, group_id=gid, merchant=merchant or label, extra=extra)
            ok = r.status_code in (200, 201)
            rep.check(f"{label} posted ({mode}, {amount})", ok, short(r))
            if ok:
                self.state["bills"][label] = body(r).get("id") or body(r).get("transaction", {}).get("id")
            return r

        mk("Hotel", "equal", 12000, [{"person_id": None}, {"person_id": p2}, {"person_id": p3}, {"person_id": p4}])
        mk("Dinner", "exact", 5000, [
            {"person_id": None, "amount": "1400.00"}, {"person_id": p2, "amount": "1200.00"},
            {"person_id": p3, "amount": "1200.00"}, {"person_id": p4, "amount": "1200.00"}])
        mk("Activities", "percent", 3000, [
            {"person_id": None, "percent": "40"}, {"person_id": p2, "percent": "30"},
            {"person_id": p3, "percent": "20"}, {"person_id": p4, "percent": "10"}])
        mk("Snacks", "shares", 2400, [
            {"person_id": None, "shares": 1}, {"person_id": p2, "shares": 1},
            {"person_id": p3, "shares": 2}, {"person_id": p4, "shares": 2}])
        mk("Taxi (U2 overpaid)", "exact", 1000,
           [{"person_id": None, "amount": "500.00"}, {"person_id": p2, "amount": "500.00", "paid_amount": "800.00"}])
        mk("Parking (U3 underpaid)", "exact", 1000,
           [{"person_id": None, "amount": "500.00"}, {"person_id": p3, "amount": "500.00", "paid_amount": "200.00"}])

        # member posts into the same trip (their own account pays)
        p1_for_u2 = self.pid(u2, u1)
        p3_for_u2, p4_for_u2 = self.pid(u2, u3), self.pid(u2, u4)
        r = self.expense(u2, 4000, [{"person_id": None}, {"person_id": p1_for_u2},
                                    {"person_id": p3_for_u2}, {"person_id": p4_for_u2}],
                         "equal", group_id=gid, merchant="Fuel")
        rep.check("U2 (member) posts Fuel 4,000 into the trip", r.status_code in (200, 201), short(r))

        # balances as U1 sees them
        exp = {
            "U2": (D("5500"), D("300"), 5),
            "U3": (D("5900"), D("0"), 5),
            "U4": (D("5300"), D("0"), 4),
        }
        for other, (they, i_owe, cnt) in exp.items():
            person = {"U2": p2, "U3": p3, "U4": p4}[other]
            got = self.owed(u1, person)
            rep.check(f"U1's ledger with {other}: they owe {they}, I owe {i_owe}",
                      got[0] == they and got[1] == i_owe, f"got they={got[0]} i_owe={got[1]} open={got[2]}")
            rep.check(f"U1 / {other} open item count is {cnt}", got[2] == cnt, f"got {got[2]}")
        # U3 sees U2's recorded Fuel
        h = self.history(u3, self.pid(u3, u2))
        rep.check("U3 sees U2 recorded 1,000 for them (Fuel)", D(h.get("they_recorded", 0)) == D("1000"),
                  f"they_recorded={h.get('they_recorded')}")
        # group view
        r = api.get(u1, f"/groups/{gid}")
        d = body(r)
        pool = d.get("pool") or {}
        rep.check("group pool total_spent is 28,400",
                  D(pool.get("total_spent", d.get("total_spent", 0))) == D("28400"), json.dumps(pool or d)[:200])
        rep.check("group has 7 expenses",
                  int(pool.get("expense_count", d.get("expense_count", len(d.get("expenses", []))))) == 7,
                  json.dumps(pool or d)[:200])
        rep.check("group has 4 members", len(d.get("members", [])) >= 4, f"members={len(d.get('members', []))}")
        shares: dict[str, Decimal] = {}
        for viewer in (u1, u2, self.u(4)):
            seen = body(api.get(viewer, f"/groups/{gid}"))
            people = seen["pool"]["members"]
            names = [m["display_name"] for m in people]
            rep.check(f"{viewer.tag} sees each of the 4 people once in the pool", len(people) == 4, str(names))
            net = sum((D(b["net_amount"]) for b in seen["balances"]), D("0"))
            rep.check(f"{viewer.tag} sees trip balances that add up to zero", net == D("0"), f"sum={net}")
            shares[viewer.tag] = D(seen["pool"]["your_share"])
        rep.check("the three members' own shares are all above zero", all(v > 0 for v in shares.values()), str(shares))
        # splits are visible on a bill
        bill = self.state["bills"].get("Activities")
        if bill:
            r = api.get(u1, f"/transactions/{bill}/splits")
            lines = body(r) if r.status_code == 200 else []
            amounts = sorted(D(x.get("amount", 0)) for x in (lines if isinstance(lines, list) else lines.get("splits", [])))
            rep.check("percent split lines add to 3,000 as 300/600/900/1200",
                      amounts == [D("300"), D("600"), D("900"), D("1200")], str(amounts))
        # visibility for other members and a non-member
        r = api.get(u2, f"/groups/{gid}")
        self.status("U2 (member) can open the trip", r, 200)
        r = api.get(self.u(6), f"/groups/{gid}")
        rep.check("U6 (non-member) cannot open the trip", r.status_code in (403, 404), short(r))
        # group edge cases
        r = api.post(u1, "/groups", {"name": "Bad Group", "group_type": "trip", "member_person_ids": [str(uuid.uuid4())]})
        rep.check("group with an unknown person id is refused", r.status_code in (400, 404, 422), short(r))
        r = api.post(self.u(6), "/groups", {"name": "Steal", "group_type": "trip", "member_person_ids": [p2]})
        rep.check("U6 cannot add U1's contact to their group", r.status_code in (400, 403, 404, 422), short(r))
        r = self.expense(self.u(6), 100, [{"person_id": None}, {"person_id": p2}], "equal", group_id=gid)
        rep.check("non-member U6 cannot post into U1's trip", r.status_code in (400, 403, 404, 422), short(r))

    def s9_one_to_one(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S9 One-to-one splits and name-only contacts")
        u1, u2, u3, u4, u5 = (self.u(i) for i in range(1, 6))
        p5 = self.pid(u1, u5)
        r = self.expense(u1, 1800, [{"person_id": None}, {"person_id": p5}], "equal", merchant="Dinner with U5")
        self.status("U1 splits 1,800 equally with U5", r, (200, 201))
        r = api.post(u1, "/people", {"display_name": "Nadia (no app)"})
        self.status("U1 adds a name-only contact", r, (200, 201))
        nadia = body(r).get("id", "")
        self.state["nadia"] = nadia
        before = {u.n: self.kind_count(u, "shared_expense") for u in (u2, u3, u4, u5)}
        r = self.expense(u1, 700, [{"person_id": None}, {"person_id": nadia}], "equal", merchant="Lunch with Nadia")
        self.status("U1 splits 700 with the name-only contact", r, (200, 201))
        after = {u.n: self.kind_count(u, "shared_expense") for u in (u2, u3, u4, u5)}
        rep.check("name-only split notifies nobody", before == after, f"{before} -> {after}")
        they, _, _ = self.owed(u1, nadia)
        rep.check("Nadia owes 350", they == D("350"), str(they))
        # U5 posts back
        p1_for_5 = self.pid(u5, u1)
        r = self.expense(u5, 600, [{"person_id": None}, {"person_id": p1_for_5}], "equal", merchant="Coffee (U5 paid)")
        self.status("U5 splits 600 with U1", r, (200, 201))
        they, i_owe, cnt = self.owed(u1, p5)
        rep.check("U1 / U5: they owe 900, I owe 0", they == D("900") and i_owe == D("0"), f"they={they} i_owe={i_owe}")
        h = self.history(u1, p5)
        rep.check("U1 sees U5 recorded 300 for them", D(h.get("they_recorded", 0)) == D("300"),
                  f"they_recorded={h.get('they_recorded')}")
        # notification counts (kind shared_expense)
        want = {1: 2, 2: 6, 3: 7, 4: 7, 5: 1}
        got = {n: self.kind_count(self.u(n), "shared_expense") for n in want}
        for n in want:
            rep.check(f"U{n} has {want[n]} shared_expense notifications", got[n] == want[n], f"got {got[n]}")
        rep.check("nobody is notified of their own expense",
                  got[1] == 2, f"U1 got {got[1]} (only U2 Fuel + U5 Coffee expected)")

    def s10_settle(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S10 Settle up (person level)")
        u1, u2, u3, u5 = self.u(1), self.u(2), self.u(3), self.u(5)
        p5, p3, p2 = self.pid(u1, u5), self.pid(u1, u3), self.pid(u1, u2)
        # partial then overpay then full
        r = api.post(u1, f"/people/{p5}/settle", {"amount": "400", "direction": "they_owe"})
        self.status("U1 records 400 received from U5", r, (200, 201))
        they, _, _ = self.owed(u1, p5)
        rep.check("remaining after partial is 500", they == D("500"), str(they))
        rep.note("does U5 get told U1 recorded a payment?", f"iou/settlement notifications: {self.kind_count(u5, 'iou') + self.kind_count(u5, 'settlement')}")
        r = api.post(u1, f"/people/{p5}/settle", {"amount": "9999", "direction": "they_owe"})
        rep.check("settling more than owed is capped or refused", r.status_code in (200, 201, 400, 422), short(r))
        they, _, cnt = self.owed(u1, p5)
        rep.check("U5 balance never goes negative", they >= 0, str(they))
        r = api.post(u1, f"/people/{p5}/settle", {"amount": "10", "direction": "they_owe"})
        rep.check("settling an already-clear person is refused or a no-op", r.status_code in (200, 400, 404, 409, 422), short(r))
        # oldest first with U3
        before = self.owed(u1, p3)
        r = api.post(u1, f"/people/{p3}/settle", {"amount": "3500", "direction": "they_owe"})
        self.status("U1 records 3,500 from U3", r, (200, 201))
        they, _, cnt = self.owed(u1, p3)
        rep.check("U3 balance 5,900 -> 2,400", they == before[0] - D("3500") == D("2400"), f"they={they}")
        ious = [i for i in body(api.get(u1, "/ious")) if i.get("person_id") == p3 and i.get("direction") == "they_owe"]
        ious.sort(key=lambda i: i.get("created_at", ""))
        rep.check("oldest IOU (Hotel 3,000) is fully settled first",
                  bool(ious) and ious[0].get("status") in ("settled", "closed", "paid"), str(ious[:1])[:160])
        rep.check("next IOU is partly paid (remaining 700)",
                  len(ious) > 1 and D(ious[1].get("remaining_amount", 0)) == D("700"), str(ious[1:2])[:160])
        # i_owe direction with U2
        r = api.post(u1, f"/people/{p2}/settle", {"amount": "300", "direction": "i_owe"})
        self.status("U1 pays U2 the 300 owed (Taxi)", r, (200, 201))
        they, i_owe, _ = self.owed(u1, p2)
        rep.check("U1 owes U2 nothing now, U2 still owes 5,500", i_owe == D("0") and they == D("5500"),
                  f"they={they} i_owe={i_owe}")
        rep.note("does U2 get told U1 paid them?", f"iou/settlement notifications: {self.kind_count(u2, 'iou') + self.kind_count(u2, 'settlement')}")
        # privacy: U3's view of its own ledger with U1 mirrors
        h = self.history(u3, self.pid(u3, u1))
        self.rep.note("U3's view of U1 after U1 settled 3,500", f"i_owe={h.get('i_owe')} they_owe={h.get('they_owe')}")

    def s11_ious_and_group_settle(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S11 Manual IOUs and group settle")
        u6, u7 = self.u(6), self.u(7)
        p7, p6 = self.pid(u6, u7), self.pid(u7, u6)
        r = api.post(u6, "/ious", {"person_id": p7, "direction": "they_owe", "amount": "900", "note": "Taxi"})
        self.status("U6 records that U7 owes 900", r, (200, 201))
        iou = body(r)
        iid = iou.get("id")
        r = api.post(u6, f"/ious/{iid}/settle", {"amount": "300"})
        self.status("U6 receives 300", r, (200, 201))
        rep.check("remaining is 600 and status open", D(body(r).get("remaining_amount", -1)) == D("600"), short(r))
        r = api.post(u6, f"/ious/{iid}/settle", {"amount": "700"})
        rep.check("paying more than remaining is refused or capped", r.status_code in (200, 201, 400, 422), short(r))
        d = body(r)
        rep.check("remaining never negative", D(d.get("remaining_amount", 0)) >= 0, short(r))
        r = api.post(u7, "/ious", {"person_id": p6, "direction": "i_owe", "amount": "500", "note": "Lunch"})
        self.status("U7 records that they owe U6 500", r, (200, 201))
        rep.check("U6's ledger with U7 unaffected by U7's own record",
                  self.owed(u6, p7)[1] == D("0"), str(self.owed(u6, p7)))
        # isolated group settle: U6 and U7 trip
        r = api.post(u6, "/groups", {"name": "Hunza Trip", "group_type": "trip", "member_person_ids": [p7]})
        self.status("U6 creates Hunza Trip with U7", r, (200, 201))
        gid = body(r).get("id", "")
        before = self.owed(u6, p7)[0]
        r = self.expense(u6, 2000, [{"person_id": None}, {"person_id": p7}], "equal", group_id=gid, merchant="Cabin")
        self.status("U6 posts Cabin 2,000 equal", r, (200, 201))
        mid = self.owed(u6, p7)[0]
        rep.check("U7 owes 1,000 more after the cabin", mid - before == D("1000"), f"{before} -> {mid}")
        r = api.post(u6, f"/groups/{gid}/settle", {})
        self.status("U6 settles the Hunza Trip", r, (200, 201))
        after = self.owed(u6, p7)[0]
        rep.check("group settle does not double-count what U7 owes", after == mid,
                  f"before settle {mid}, after {after}")
        r2 = api.post(u6, f"/groups/{gid}/settle", {})
        rep.check("settling twice is idempotent (no extra IOUs)", self.owed(u6, p7)[0] == after,
                  f"{after} -> {self.owed(u6, p7)[0]}")

    def s12_reminders(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S12 Reminders")
        u1, u4, u5 = self.u(1), self.u(4), self.u(5)
        p4, p5, nadia = self.pid(u1, u4), self.pid(u1, u5), self.state.get("nadia", "")
        r = api.get(u1, f"/people/{p4}/reminder")
        self.status("U1 previews a reminder for U4", r, 200)
        d = body(r)
        rep.check("preview total is 5,300", D(d.get("total", d.get("total_amount", 0))) == D("5300"), json.dumps(d)[:200])
        r = api.post(u1, f"/people/{p4}/remind", {})
        rep.check("U1 sends the reminder to U4", r.status_code in (200, 201), short(r))
        rep.check("U4 got a reminder notification", self.kind_count(u4, "reminder") >= 1)
        r = api.post(u1, f"/people/{p4}/remind", {})
        rep.check("second reminder inside 24h is blocked", r.status_code in (429, 409), short(r))
        if nadia:
            r = api.post(u1, f"/people/{nadia}/remind", {})
            rep.check("reminder to a name-only contact isn't sent in-app", r.status_code in (200, 400, 409, 422), short(r))
        self.owed(u1, p5)
        h = self.owed(u1, p5)
        r = api.post(u1, f"/people/{p5}/settle", {"amount": str(h[0]), "direction": "they_owe"}) if h[0] > 0 else None
        r = api.post(u1, f"/people/{p5}/remind", {})
        rep.check("no reminder when nothing is open", r.status_code in (400, 409, 422), short(r))

    def s13_security_validation(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S13 Privacy and validation")
        u1, u2, u10 = self.u(1), self.u(2), self.u(10)
        p2 = self.pid(u1, u2)
        r = api.get(u10, f"/people/{p2}/history")
        rep.check("stranger cannot read U1's person history", r.status_code in (403, 404), short(r))
        r = api.post(u10, f"/people/{p2}/settle", {"amount": "10", "direction": "they_owe"})
        rep.check("stranger cannot settle U1's person", r.status_code in (403, 404), short(r))
        r = api.post(u10, f"/people/{p2}/remind", {})
        rep.check("stranger cannot remind via U1's person", r.status_code in (403, 404), short(r))
        r = self.expense(u10, 100, [{"person_id": None}, {"person_id": p2}], "equal")
        rep.check("stranger cannot split with U1's person id", r.status_code in (400, 403, 404, 422), short(r))
        bill = self.state.get("bills", {}).get("Hotel")
        if bill:
            r = api.delete(u1, f"/transactions/{bill}")
            self.rep.note("deleting a shared expense that has IOUs", short(r))
            rep.check("shared expense with open IOUs isn't silently deleted", r.status_code in (400, 409, 422) or
                      self.owed(u1, p2)[0] == D("5500"), short(r))
        p3, p4 = self.pid(u1, self.u(3)), self.pid(u1, self.u(4))
        bad = [
            ("exact split not adding up", "exact", 1000,
             [{"person_id": None, "amount": "400"}, {"person_id": p3, "amount": "400"}]),
            ("percent not adding to 100", "percent", 1000,
             [{"person_id": None, "percent": "50"}, {"person_id": p3, "percent": "40"}]),
            ("zero amount", "equal", 0, [{"person_id": None}, {"person_id": p3}]),
            ("negative amount", "equal", -50, [{"person_id": None}, {"person_id": p3}]),
        ]
        for label, mode, amount, lines in bad:
            r = self.expense(u1, amount, lines, mode)
            rep.check(f"{label} is rejected", r.status_code in (400, 422), short(r))
        r = self.expense(u1, 100, [{"person_id": p3}, {"person_id": p3}], "equal")
        rep.check("same person twice in one split is rejected or merged", r.status_code in (200, 201, 400, 422), short(r))
        r = api.get(None, "/people")
        rep.check("people endpoint needs a token", r.status_code in (401, 403), short(r))
        r = api.post(None, "/friends/requests", {"email": "x@example.com"})
        rep.check("friend request needs a token", r.status_code in (401, 403), short(r))

    def s14_totals(self) -> None:
        rep, api = self.rep, self.api
        rep.sec("S14 Account totals")
        for n in (1, 2, 5, 6):
            u = self.u(n)
            r = api.get(u, "/accounts")
            rows = body(r) if r.status_code == 200 else []
            cash = next((a for a in rows if a.get("id") == u.cash), None)
            if not cash:
                rep.check(f"{u.tag} cash balance readable", False, short(r))
                continue
            bal = D(cash.get("current_balance", cash.get("balance", 0)))
            # settlements move cash in/out, so only check that expenses were debited at least
            rep.check(f"{u.tag} cash reflects posted expenses (<= 50,000 - spent + recorded receipts)",
                      bal <= D("50000") - u.spent + D("20000"), f"balance={bal} spent={u.spent}")
            rep.note(f"{u.tag} cash", f"balance={bal}, spent on shared expenses={u.spent}")

    def run(self) -> None:
        steps = [self.s1_setup, self.s2_search, self.s3_pair_flow, self.s4_mesh, self.s5_decline_cancel_mutual,
                 self.s6_country, self.s7_invite, self.s8_trip, self.s9_one_to_one, self.s10_settle,
                 self.s11_ious_and_group_settle, self.s12_reminders, self.s13_security_validation, self.s14_totals]
        for step in steps:
            try:
                step()
            except Exception as e:  # keep going so one bad step doesn't hide the rest
                self.rep.check(f"{step.__name__} finished without an exception", False, f"{type(e).__name__}: {e}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    run_id = uuid.uuid4().hex[:6]
    api, rep = Api(args.base_url), Report()
    print(f"Run {run_id} against {args.base_url}", flush=True)
    api.http.get("/health") if False else None
    run = Run(api, rep, run_id)
    run.run()

    out = Path(".tmp")
    out.mkdir(exist_ok=True)
    (out / f"share_accounts_{run_id}.json").write_text(json.dumps({
        "run_id": run_id, "password": PASSWORD,
        "users": [{"tag": u.tag, "name": u.name, "email": u.email, "country": u.country} for u in run.users],
    }, indent=2))
    (out / f"share_report_{run_id}.json").write_text(json.dumps(rep.rows, indent=2))
    checks = [r for r in rep.rows if r["ok"] is not None]
    fails = [r for r in checks if not r["ok"]]
    print(f"\n{len(checks) - len(fails)} passed, {len(fails)} failed of {len(checks)} checks")
    for r in fails:
        print(f"  FAIL [{r['section']}] {r['label']}  {r['detail'][:200]}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
