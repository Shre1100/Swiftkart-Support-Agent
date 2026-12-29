from fastapi.testclient import TestClient

from app.main import app

CSV = (
    "ticket_id,received_at,customer_name,channel,message\n"
    'T1,2026-11-20 10:00,Aarav Sharma,email,"Where is sk 100001???\n\nRegards,\nAarav\nMob: 9811111111"\n'
    "T2,2026-11-20 12:00,Aarav Sharma,email,Any update?? Where is sk 100001?\n"
    "T3,2026-11-20 13:00,Neha,whatsapp,ok thanks\n"
    "T4,14/11/2026 9:32 AM,Zoya,web_form,mera parcel SK-4521 abhi tak nahi aaya\n"
)


def test_upload_clean_and_list():
    with TestClient(app) as client:
        r = client.post("/ingest", files={"file": ("t.csv", CSV, "text/csv")})
        assert r.status_code == 200, r.text
        rep = r.json()
        assert rep["total_tickets"] == 4 and rep["duplicates"] == 1
        assert rep["noise"]["acknowledgement"] == 1
        assert rep["order_id_on_real_messages"]["malformed_unrecoverable"] == 1

        items = {i["ticket_id"]: i for i in client.get("/tickets?limit=10").json()["items"]}
        assert items["T1"]["order_id"] == "SK-100001"
        assert "Regards" not in items["T1"]["clean_text"]
        assert items["T2"]["duplicate_of"] == "T1"
        assert items["T3"]["category"] == "not_a_complaint"
        assert items["T4"]["language"] == "hinglish"

        # uploading the same file again must not create new tickets
        again = client.post("/ingest", files={"file": ("t.csv", CSV, "text/csv")}).json()
        assert again["new_tickets_stored"] == 0 and again["total_tickets"] == 4

        assert client.get("/ingest/report").json()["total_tickets"] == 4
        flagged = client.get("/tickets?flag=hinglish").json()
        assert flagged["total"] == 1


def test_bad_csv_rejected():
    with TestClient(app) as client:
        r = client.post("/ingest", files={"file": ("t.csv", "a,b\n1,2\n", "text/csv")})
        assert r.status_code == 400
