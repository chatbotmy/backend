"""Alur lengkap lewat API, dengan koneksi database terpisah per request seperti saat berjalan.

Admin mengunggah dan mengindeks dokumen, karyawan bertanya, lalu auditor memeriksa jejaknya.
"""

import csv
import io
import json

from app.core.config import get_settings
from app.services import indexing_service

CUTI = "Cuti tahunan karyawan adalah dua belas hari kerja. Pengajuan cuti lewat atasan langsung."
GAJI = "Bonus direksi cuti tahunan dirahasiakan. Angka bonus hanya untuk dewan."


def test_alur_admin_karyawan_auditor(real_login, fake_llm, fake_embedder, monkeypatch):
    monkeypatch.setattr(get_settings(), "embedding_model", fake_embedder.model_name)
    admin = real_login("super_admin")
    tags = {
        row["name"]: row["classificationId"]
        for row in admin.get("/api/admin/classifications").json()
    }
    for name, content, tag in [("cuti.txt", CUTI, "Finance"), ("bonus.txt", GAJI, "Confidential")]:
        response = admin.post(
            "/api/admin/documents",
            files={"file": (name, content.encode())},
            data={"classificationIds": str(tags[tag])},
        )
        assert response.status_code == 201, response.text

    response = admin.post("/api/admin/documents/index")
    assert response.status_code == 202
    indexing_service.wait_for_jobs()
    (job,) = admin.get("/api/admin/index-jobs").json()
    assert (job["status"], job["documentsProcessed"]) == ("SUCCESS", 2)
    listed = admin.get("/api/admin/documents").json()["items"]
    assert {item["name"]: item["indexStatus"] for item in listed} == {
        "cuti.txt": "INDEXED",
        "bonus.txt": "INDEXED",
    }

    karyawan = real_login("karyawan_user")
    assert karyawan.get("/api/metrics").status_code == 403
    fake_llm.reply("Cuti tahunan dua belas hari kerja [1].")
    response = karyawan.post("/api/chat", json={"question": "Berapa hari cuti tahunan?"})
    assert response.status_code == 200, response.text
    message = response.json()["message"]
    assert message["answer"] == "Cuti tahunan dua belas hari kerja [1]."
    assert [source["documentName"] for source in message["sources"]] == ["cuti.txt"]
    prompt = json.loads(fake_llm.requests[0].content)["messages"][1]["content"]
    assert "dua belas hari" in prompt
    assert "Bonus direksi" not in prompt

    feedback = f"/api/chat/messages/{message['messageId']}/feedback"
    assert karyawan.put(feedback, json={"rating": "up"}).status_code == 200
    (history,) = karyawan.get("/api/chat/history").json()["items"]
    assert history["historyId"] == response.json()["historyId"]

    auditor = real_login("auditor_int")
    logs = auditor.get("/api/audit-logs", params={"action": "QUERY"}).json()
    (query,) = logs["items"]
    assert query["username"] == "karyawan_user"
    assert query["detail"] == "Berapa hari cuti tahunan?"
    assert query["documents"] == ["cuti.txt"]
    assert query["status"] == "Berhasil"
    denied = auditor.get("/api/audit-logs", params={"action": "ACCESS_DENIED"}).json()
    assert [item["detail"] for item in denied["items"]] == ["GET /api/metrics"]

    exported = auditor.get("/api/audit-logs/export", params={"action": "QUERY"})
    rows = list(csv.reader(io.StringIO(exported.text.lstrip("﻿"))))
    assert rows[1][5] == "Berapa hari cuti tahunan?"

    metrics = auditor.get("/api/metrics").json()
    assert metrics["documents"]["indexed"] == 2
    assert metrics["vectorDb"]["status"] == "Healthy"
    assert metrics["last24h"]["questions"] == 1
    assert metrics["last24h"]["answered"] == 1
    assert metrics["last24h"]["likes"] == 1
    assert metrics["last24h"]["accessDenied"] == 1
    assert metrics["responseTime"]["samples"] == 1
    assert metrics["activeUsers"] == 1

    actions = [
        item["action"]
        for item in auditor.get("/api/audit-logs", params={"order": "asc"}).json()["items"]
    ]
    assert actions[:4] == [
        "LOGIN_ATTEMPT",
        "DOCUMENT_UPLOADED",
        "DOCUMENT_UPLOADED",
        "INDEX_STARTED",
    ]
    assert "AUDIT_EXPORTED" in actions
