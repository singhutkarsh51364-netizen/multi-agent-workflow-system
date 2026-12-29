"""The web server, used the way the browser uses it, by several people."""

import pytest
from fastapi.testclient import TestClient

from agentflow import accounts, api, memory, service, store

PASSWORD = "correct horse"


@pytest.fixture(autouse=True)
def run_at_once(monkeypatch):
    """Finish the work before the request returns, so tests don't have to wait."""
    monkeypatch.setattr(service, "_dispatch", service.execute_run)
    api.tries.failed.clear()


class Person:
    def __init__(self, name, **extra):
        self.browser = TestClient(api.app)
        self.email = f"{name.lower()}@example.com"
        details = {"name": name, "email": self.email, "password": PASSWORD}
        self.me = self.ok("post", "/signup", json={**details, **extra})
        self.id = self.me["user"]["id"]

    def call(self, method, path, **kwargs):
        return self.browser.request(method, f"/api{path}", **kwargs)

    def ok(self, method, path, **kwargs):
        response = self.call(method, path, **kwargs)
        assert response.status_code == 200, response.text
        return response.json()

    def workspaces(self):
        return {workspace["name"]: workspace for workspace in self.ok("get", "/me")["workspaces"]}

    def status(self, method, path, **kwargs):
        return self.call(method, path, **kwargs).status_code


@pytest.fixture
def team():
    """Asha owns the team Design, and Ravi joined with the invite link."""
    asha = Person("Asha")
    team_id = asha.ok("post", "/workspaces", json={"name": "Design"})["id"]
    ravi = Person("Ravi", invite=asha.workspaces()["Design"]["invite"])
    return asha, ravi, team_id


def test_everybody_gets_a_personal_workspace():
    asha = Person("Asha")
    [workspace] = asha.me["workspaces"]
    assert workspace["personal"] and workspace["invite"] is None


def test_signing_out_and_in():
    asha = Person("Asha")
    asha.ok("post", "/logout")
    assert asha.status("get", "/me") == 401
    wrong = {"email": asha.email, "password": "wrong"}
    assert asha.status("post", "/login", json=wrong) == 400
    asha.ok("post", "/login", json={"email": "ASHA@example.com ", "password": PASSWORD})
    assert asha.status("get", "/me") == 200


def test_the_cookie_is_hidden_from_scripts_and_the_password_from_the_database():
    asha = Person("Asha")
    response = asha.call("post", "/login", json={"email": asha.email, "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert accounts.find_user(asha.email).password.startswith("$argon2id$")


def test_too_many_wrong_passwords():
    asha = Person("Asha")
    wrong = {"email": asha.email, "password": "wrong"}
    codes = [asha.status("post", "/login", json=wrong) for _ in range(api.MAX_TRIES + 1)]
    assert codes == [400] * api.MAX_TRIES + [429]


@pytest.mark.parametrize(
    "change",
    [{"email": "asha@example.com"}, {"email": "nope"}, {"password": "short"}, {"name": " "}],
)
def test_sign_up_problems(change):
    asha = Person("Asha")
    details = {"name": "B", "email": "b@example.com", "password": PASSWORD, **change}
    assert asha.status("post", "/signup", json=details) == 400


def test_sign_up_can_need_an_invite(monkeypatch, team):
    asha, _, _ = team
    monkeypatch.setattr(accounts.get_settings(), "open_signup", False)
    details = {"name": "B", "email": "b@example.com", "password": PASSWORD}
    assert asha.status("post", "/signup", json=details) == 403
    Person("Meera", invite=asha.workspaces()["Design"]["invite"])


def test_changing_the_password_signs_out_other_browsers():
    asha = Person("Asha")
    other = TestClient(api.app)
    other.post("/api/login", json={"email": asha.email, "password": PASSWORD})
    new = {"current": PASSWORD, "new": "another password"}
    assert asha.status("post", "/me/password", json={**new, "current": "wrong"}) == 400
    asha.ok("post", "/me/password", json=new)
    assert asha.status("get", "/me") == 200
    assert other.get("/api/me").status_code == 401


def test_other_websites_cannot_send_changes():
    asha = Person("Asha")
    evil = {"Origin": "https://evil.example"}
    assert asha.status("post", "/workspaces", json={"name": "X"}, headers=evil) == 403


def test_teammates_see_each_other_and_each_others_runs(team):
    asha, ravi, team_id = team
    members = ravi.ok("get", f"/workspaces/{team_id}/members")
    assert [(member["name"], member["role"]) for member in members] == [
        ("Asha", "owner"),
        ("Ravi", "member"),
    ]
    run_id = asha.ok("post", f"/workspaces/{team_id}/runs", json={"goal": "Quantum chips"})["id"]
    assert ravi.workspaces()["Design"]["waiting"] == 1
    [listed] = ravi.ok("get", f"/workspaces/{team_id}/runs")
    assert (listed["id"], listed["started_by"], listed["status"]) == (run_id, "Asha", "waiting")

    ravi.ok("post", f"/runs/{run_id}/reply", json={"action": "answer", "message": "Use notes"})
    run = asha.ok("get", f"/runs/{run_id}")
    assert run["status"] == "done"
    assert run["step"] == len(run["plan"]) > 0
    assert [e["person"] for e in run["events"] if e["kind"] == "human"] == ["Ravi"]
    assert "**Ravi:** Use notes" in asha.call("get", f"/runs/{run_id}/report").text
    late = {"action": "stop"}
    assert asha.status("post", f"/runs/{run_id}/reply", json=late) == 400


def test_outsiders_see_nothing(team):
    asha, _, team_id = team
    run_id = asha.ok("post", f"/workspaces/{team_id}/runs", json={"goal": "Quantum chips"})["id"]
    eve = Person("Eve")
    space = f"/workspaces/{team_id}"
    attempts = [
        ("get", f"/runs/{run_id}", {}),
        ("get", f"/runs/{run_id}/report", {}),
        ("post", f"/runs/{run_id}/reply", {"json": {"action": "stop"}}),
        ("post", f"/runs/{run_id}/retry", {}),
        ("get", f"{space}/runs", {}),
        ("post", f"{space}/runs", {"json": {"goal": "Hi"}}),
        ("get", f"{space}/members", {}),
        ("get", f"{space}/documents", {}),
        ("post", f"{space}/documents", {"files": {"file": ("a.md", b"Hi")}}),
        ("delete", f"{space}/documents?name=a.md", {}),
        ("patch", space, {"json": {"name": "Mine"}}),
        ("post", f"{space}/invite", {}),
        ("delete", f"{space}/members/{asha.id}", {}),
        ("patch", f"{space}/members/{eve.id}", {"json": {"role": "owner"}}),
    ]
    assert [eve.status(method, path, **body) for method, path, body in attempts] == [404] * 14
    eve.ok("post", "/logout")
    assert [eve.status(method, path, **body) for method, path, body in attempts] == [401] * 14


def test_documents_and_memories_stay_in_their_workspace(team):
    asha, ravi, team_id = team
    file = {"file": ("budget.md", b"The remote work budget is 25,000 rupees.")}
    added = asha.ok("post", f"/workspaces/{team_id}/documents", files=file)
    assert added["message"] == "Added budget.md."
    [document] = ravi.ok("get", f"/workspaces/{team_id}/documents")
    assert (document["name"], document["added_by"]) == ("budget.md", "Asha")

    goal = {"json": {"goal": "What is the remote work budget?"}}
    in_team = ravi.ok("post", f"/workspaces/{team_id}/runs", **goal)["id"]
    assert "25,000" in ravi.ok("get", f"/runs/{in_team}")["answer"]

    # The same person asks alone, where neither the document nor the earlier answer exists.
    personal = ravi.workspaces()["Personal"]["id"]
    alone = ravi.ok("post", f"/workspaces/{personal}/runs", **goal)["id"]
    assert "25,000" not in str(ravi.ok("get", f"/runs/{alone}"))
    assert ravi.ok("get", f"/workspaces/{personal}/documents") == []

    # A file with the same name elsewhere is a different file.
    ravi.ok("post", f"/workspaces/{personal}/documents", files={"file": ("budget.md", b"Mine")})
    ravi.ok("delete", f"/workspaces/{personal}/documents", params={"name": "budget.md"})
    assert len(asha.ok("get", f"/workspaces/{team_id}/documents")) == 1


def test_only_owners_manage_the_team(team):
    asha, ravi, team_id = team
    space = f"/workspaces/{team_id}"
    assert ravi.workspaces()["Design"]["invite"] is None
    assert ravi.status("post", f"{space}/invite") == 403
    assert ravi.status("patch", space, json={"name": "Ravi's"}) == 403
    assert ravi.status("delete", f"{space}/members/{asha.id}") == 403
    assert ravi.status("patch", f"{space}/members/{ravi.id}", json={"role": "owner"}) == 403

    assert asha.status("delete", f"{space}/members/{asha.id}") == 400  # the last owner
    asha.ok("patch", f"{space}/members/{ravi.id}", json={"role": "owner"})
    asha.ok("delete", f"{space}/members/{asha.id}")
    assert asha.status("get", f"{space}/runs") == 404
    assert "Design" in ravi.workspaces()


def test_a_removed_member_needs_a_new_invite(team):
    asha, ravi, team_id = team
    old = asha.workspaces()["Design"]["invite"]
    asha.ok("delete", f"/workspaces/{team_id}/members/{ravi.id}")
    new = asha.ok("post", f"/workspaces/{team_id}/invite")["invite"]
    assert ravi.status("post", f"/invites/{old}") == 404
    assert ravi.ok("get", f"/invites/{new}") == {"team": "Design", "members": 1}
    assert ravi.ok("post", f"/invites/{new}") == {"id": team_id}
    ravi.ok("post", f"/invites/{new}")  # joining twice is fine
    assert "Design" in ravi.workspaces()


def test_a_personal_workspace_cannot_be_shared_or_left():
    asha = Person("Asha")
    space = f"/workspaces/{asha.me['workspaces'][0]['id']}"
    assert asha.status("post", f"{space}/invite") == 403
    assert asha.status("delete", f"{space}/members/{asha.id}") == 403


def test_the_first_person_gets_the_work_from_before_accounts():
    memory.add_document("budget.md", ["The remote work budget is 25,000 rupees."])
    run_id = store.create_run("What is the remote work budget?")
    service.execute_run(run_id)

    asha, ravi = Person("Asha"), Person("Ravi")
    mine, theirs = asha.me["workspaces"][0]["id"], ravi.me["workspaces"][0]["id"]
    assert [run["id"] for run in asha.ok("get", f"/workspaces/{mine}/runs")] == [run_id]
    assert len(asha.ok("get", f"/workspaces/{mine}/documents")) == 1
    assert memory.recall("What is the remote work budget?", mine)
    assert ravi.ok("get", f"/workspaces/{theirs}/runs") == []
    assert ravi.ok("get", f"/workspaces/{theirs}/documents") == []
    assert ravi.status("get", f"/runs/{run_id}") == 404


def test_every_address_shows_the_app_and_nothing_outside_it():
    browser = TestClient(api.app)
    page = browser.get("/runs/123")
    assert page.status_code == 200 and '<div id="root">' in page.text
    assert browser.get("/%2e%2e/api.py").text == page.text
    assert browser.get("/api/nothing").status_code == 404


def test_a_teammate_checks_the_plan(team):
    asha, ravi, team_id = team
    goal = {"goal": "What is the remote work budget?", "check_plan": True}
    run_id = asha.ok("post", f"/workspaces/{team_id}/runs", json=goal)["id"]
    run = ravi.ok("get", f"/runs/{run_id}")
    assert (run["status"], run["asks"]) == ("waiting", "plan")

    look, writer = run["plan"][0], run["plan"][-1]
    path = f"/runs/{run_id}/reply"
    for bad in ([], [writer, look], [{**look, "task": " "}, writer], [writer] * 11):
        assert ravi.status("post", path, json={"action": "approve", "steps": bad}) == 400
    assert ravi.status("post", path, json={"action": "answer", "message": "Hi"}) == 400
    unknown = {"action": "approve", "steps": [{"agent": "boss", "task": "x"}]}
    assert ravi.status("post", path, json=unknown) == 422

    ravi.ok("post", path, json={"action": "approve", "steps": [look, writer]})
    run = asha.ok("get", f"/runs/{run_id}")
    assert run["plan"] == [look, writer]
    assert run["asks"] == "answer"  # the researcher has a question of its own now


def test_teammates_discuss_a_run(team):
    asha, ravi, team_id = team
    run_id = asha.ok("post", f"/workspaces/{team_id}/runs", json={"goal": "Quantum chips"})["id"]
    path = f"/runs/{run_id}/comments"
    ravi.ok("post", path, json={"message": " Looks good "})
    assert ravi.status("post", path, json={"message": " "}) == 400
    [comment] = asha.ok("get", f"/runs/{run_id}")["comments"]
    assert (comment["person"], comment["message"]) == ("Ravi", "Looks good")
    assert asha.ok("get", f"/workspaces/{team_id}/runs")[0]["comments"] == 1

    own = f"{path}/{comment['id']}"
    eve = Person("Eve")
    assert eve.status("post", path, json={"message": "Hi"}) == 404
    assert eve.status("delete", own) == 404
    assert asha.status("delete", own) == 404  # somebody else's comment
    ravi.ok("delete", own)
    assert asha.ok("get", f"/runs/{run_id}")["comments"] == []
