"""Ask AI answer quality (Phase 10 fix).

Regression for a real failure found in the demo: asking "Why did
customer retention drop in Q3?" returned four generic Company Profile
facts ("Goals: Improve customer retention in Q3. Industry: Software.
Products: Acme Cloud. Departments: …") and never stated the cause,
while the memo holding the answer showed "Match 5%" and the profile
showed "Match 95%". Root causes: the profile was hard-prepended with
score 0.95, and the extractive answerer let chunk rank beat sentence
relevance. These tests pin the fixed behaviour.
"""
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload

from app.providers import _extractive_answer


def _seed_with_profile(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_q3_retention_memo.txt"))
    r = client.put(f"/api/v1/workspaces/{ws['id']}/profile",
                   json={"industry": "Software", "products": ["Acme Cloud"],
                         "departments": ["Sales", "Support", "Engineering"],
                         "goals": ["Improve customer retention in Q3"]},
                   headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    return u, ws


def _ask(client, u, ws, question):
    r = client.post(f"/api/v1/workspaces/{ws['id']}/brain/ask",
                    json={"question": question},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 200, r.text
    return r.json()


def test_retention_why_question_states_the_cause(client):
    u, ws = _seed_with_profile(client)
    body = _ask(client, u, ws, "Why did customer retention drop in Q3?")
    answer = body["answer"].lower()
    # The direct cause, from the memo — not a profile fact.
    assert "support" in answer and "response" in answer, body["answer"]
    assert "agents left" in answer or "two support agents" in answer, body["answer"]
    assert "3.4" in body["answer"] or "96.6" in body["answer"], body["answer"]
    # The answer must not be a dump of profile facts.
    assert not body["answer"].lstrip().startswith("Goals:"), body["answer"]
    assert "Industry: Software" not in body["answer"], body["answer"]


def test_retention_citations_agree_with_ranking(client):
    u, ws = _seed_with_profile(client)
    body = _ask(client, u, ws, "Why did customer retention drop in Q3?")
    cits = body["citations"]
    assert cits, "answer must cite sources"
    # The memo — which holds the answer — is the top source, and no
    # Company Profile citation outranks it (the profile is not the
    # answer to a 'why' question at all).
    assert cits[0]["document_name"] == "acme_q3_retention_memo.txt", cits
    assert not any(c["document_name"] == "Company Profile" for c in cits), cits
    # Scores are on one scale and monotone with the ranking: the top
    # source is a near-perfect match, never "Match 5%".
    scores = [c["score"] for c in cits]
    assert scores == sorted(scores, reverse=True), scores
    assert cits[0]["score"] > 0.9, scores


def test_general_company_question_still_uses_profile(client):
    u, ws = _seed_with_profile(client)
    body = _ask(client, u, ws, "What products do we sell?")
    assert any(c["document_name"] == "Company Profile" for c in body["citations"]), body
    assert "Acme Cloud" in body["answer"], body["answer"]


def test_extractive_answerer_prefers_causal_sentence():
    chunks = [
        {"document_name": "Company Profile",
         "text": "Goals: Improve customer retention in Q3. Industry: Software. "
                 "Products: Acme Cloud. Departments: Sales, Support, Engineering."},
        {"document_name": "acme_q3_retention_memo.txt",
         "text": "Customer retention dropped this quarter. Monthly churn rose "
                 "from 2.1% in Q2 to 3.4% in Q3. The retention rate fell from "
                 "97.9% to 96.6%. The main cause identified by the Support team "
                 "is slow response times. Average first response time in Support "
                 "increased from 4 hours to 11 hours in Q3, because two support "
                 "agents left and were not replaced."},
    ]
    answer = _extractive_answer("Why did customer retention drop in Q3?", chunks)
    assert "because two support agents left" in answer, answer
    assert "slow response times" in answer, answer
    assert "Industry: Software" not in answer, answer
    # Citation markers point at the memo chunk (position 2 in the list).
    assert "[2]" in answer, answer
