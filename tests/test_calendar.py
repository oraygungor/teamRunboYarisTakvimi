import json
import unittest
from unittest.mock import patch
from scraper import parse_dates, normalize, parse_html, merge, URL, status_for
from research import unpack, validate, date_display
from datetime import date

class Dates(unittest.TestCase):
    def test_ranges(self):
        for raw, expected in {
            "28.10-02.11.2026": ("2026-10-28","2026-11-02"),
            "31.12-03.01.2027": ("2026-12-31","2027-01-03"),
            "13.12.2025-14.01.2026": ("2025-12-13","2026-01-14"),
            "05-07.08.2027": ("2027-08-05","2027-08-07"),
            "11. 04.2026": ("2026-04-11","2026-04-11"),
            "10.10.2027 TBC": ("2027-10-10","2027-10-10"),
            "03.2027 TBC": (None,None),
            "TBC.2027": (None,None),
            "31.02.2027": (None,None),
        }.items():
            self.assertEqual(parse_dates(raw), expected, raw)
    def test_roundtrip(self):
        self.assertEqual(parse_dates(date_display("2027-12-30","2028-01-02")),("2027-12-30","2028-01-02"))
    def test_status(self):
        self.assertEqual(status_for("10.10.2027 TBC"),"tentative")
        self.assertEqual(status_for("10.10.2027","",True),"cancelled_or_postponed")
        self.assertEqual(status_for("10.10.2027","İPTAL"),"cancelled")

class Scraper(unittest.TestCase):
    def test_table(self):
        html = '<table id="other"><tr><th>Yarış Tipi</th><th>Yarış Adı</th><th>Tarih</th><th>Yer</th><th>Parkur</th><th>Notlar</th></tr>'
        html += '<tr><td>OCAK</td><td>Ay</td><td></td><td></td><td></td><td></td></tr>'
        for i in range(20):
            html += f'<tr><td>🌋</td><td><a href="/race/{i}">Test {i}</a></td><td>30.01-02.02.2027</td><td>Ankara</td><td>10K<br>21K</td><td>🇹🇷</td></tr>'
        html += '</table>'
        rows = parse_html(html)
        self.assertEqual(len(rows),20)
        self.assertEqual(rows[0]["distance"],"10K 21K")
        self.assertEqual(rows[0]["link"],"https://teamrunbo.com/race/0")
        self.assertEqual(rows[0]["country"],"Türkiye")
    def test_fail_closed(self):
        with self.assertRaises(ValueError): parse_html("<html>Blocked</html>")
    def test_no_false_TR(self):
        r=normalize(dict(name="Test",date="1.1.2027",location="İsviçre",notes="WMTRC",tags=["TR"]))
        self.assertNotIn("TR",r["tags"])
        self.assertEqual(r["country"],"Diğer")
    def test_merge_and_id(self):
        old=normalize(dict(id=9,name="Example",date="1.1.2027",location="Ankara",notes="🇹🇷",link="https://example.com"))
        new=dict(old,date="3.1.2027",existing_id=9,status="confirmed",source_kind="web",verified_at="2026-12-19")
        rows=merge([old],[new],researched=True)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["id"],9)
        self.assertEqual(rows[0]["start_date"],"2027-01-03")
        self.assertEqual(merge(rows,[old])[0]["start_date"],"2027-01-03")

class Research(unittest.TestCase):
    def test_evidence(self):
        url="https://example.com/race"
        data={"output":[{"type":"web_search_call","status":"completed","action":{"sources":[{"url":url}]}},
                        {"type":"message","content":[{"type":"output_text","text":json.dumps({"races":[]})}]}]}
        _,urls,count=unpack(data)
        self.assertEqual(count,1)
        candidate={"name":"Test","start_date":"2027-01-01","end_date":"2027-01-01","location":"Bursa","country":"Türkiye","type":"Yol","status":"confirmed","sources":[url]}
        with patch("research.TODAY", return_value="2026-12-19"):
            self.assertIsNotNone(validate(candidate,urls,date(2027,1,1),date(2027,1,31),{}))
            self.assertIsNone(validate({**candidate,"sources":["https://invented.example"]},urls,date(2027,1,1),date(2027,1,31),{}))
            self.assertIsNone(validate({**candidate,"start_date":"2027-02-31"},urls,date(2027,1,1),date(2027,1,31),{}))
        with self.assertRaises(ValueError): unpack({"output":[]})

class EditionIdentity(unittest.TestCase):
    def test_move_same_edition(self):
        old=normalize(dict(id=9,name="Example",date="26.12.2026",location="Erzurum",link="https://example.com"))
        new=dict(old,date="16.01.2027",location="Erzurum, Palandöken")
        got=merge([old],[new])
        self.assertEqual(len(got),1)
        self.assertEqual(got[0]["id"],9)
        self.assertEqual(got[0]["start_date"],"2027-01-16")
    def test_two_editions_preserved(self):
        old=normalize(dict(id=9,name="Example",date="01.01.2027",location="Erzurum",link="https://example.com"))
        new=dict(old,date="01.02.2027",id=10)
        self.assertEqual(len(merge([old],[old,new])),2)
    def test_web_source_priority(self):
        old=normalize(dict(id=9,name="UTMB MCC",date="22-24.08.2027 TBC",location="Fransa",link="https://example.com/mcc",source_kind="web",status="tentative"))
        new=dict(old,date="22.08.2027",location="İsviçre",source_kind="teamrunbo",status="listed")
        got=merge([old],[new])
        self.assertEqual(len(got),1)
        self.assertEqual(got[0]["status"],"tentative")
