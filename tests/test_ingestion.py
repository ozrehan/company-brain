import io
import os

from conftest import SAMPLES, auth_headers, make_user, make_workspace, upload


def test_upload_txt_and_chunk(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    doc = upload(client, u["access_token"], ws["id"],
                 os.path.join(SAMPLES, "acme_handbook.txt"))
    assert doc["chunks"] >= 2
    assert doc["pii_flagged"] is False
    r = client.get(f"/api/v1/workspaces/{ws['id']}/documents",
                   headers=auth_headers(u["access_token"]))
    assert len(r.json()) == 1


def test_duplicate_upload_detected(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    dup = upload(client, u["access_token"], ws["id"], os.path.join(SAMPLES, "acme_handbook.txt"))
    assert dup["status"] == "duplicate"


def test_unsupported_type_rejected(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents",
                    files={"file": ("evil.exe", io.BytesIO(b"MZ..."), "application/octet-stream")},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 400


def test_fake_pdf_rejected(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents",
                    files={"file": ("fake.pdf", io.BytesIO(b"not a pdf at all"), "application/pdf")},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 400


def test_docx_and_xlsx_extraction(client):
    from docx import Document as DocxDoc
    from openpyxl import Workbook
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    buf = io.BytesIO()
    d = DocxDoc()
    d.add_paragraph("Acme retention policy: churn rose to 3.4 percent in Q3.")
    d.save(buf)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents",
                    files={"file": ("note.docx", io.BytesIO(buf.getvalue()),
                                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text
    buf2 = io.BytesIO()
    wb = Workbook()
    wb.active.append(["metric", "value"])
    wb.active.append(["churn", "3.4%"])
    wb.save(buf2)
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents",
                    files={"file": ("data.xlsx", io.BytesIO(buf2.getvalue()),
                                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201, r.text


def test_pii_flagged(client):
    u = make_user(client)
    ws = make_workspace(client, u["access_token"])
    r = client.post(f"/api/v1/workspaces/{ws['id']}/documents",
                    files={"file": ("contact.txt", io.BytesIO(
                        b"Contact Priya Sharma at priya@acme.example for details."),
                        "text/plain")},
                    headers=auth_headers(u["access_token"]))
    assert r.status_code == 201
    assert r.json()["pii_flagged"] is True
    assert "email" in r.json()["pii_types"]
