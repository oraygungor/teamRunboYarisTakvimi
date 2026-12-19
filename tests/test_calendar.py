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

class CuratedImportProtection(unittest.TestCase):
    def record(self, **fields):
        return normalize({"id": 9, "name": "Example Race", "date": "10.03.2027",
            "location": "Ankara", "distance": "10K", "link": "https://example.com/old",
            "notes": "TR", **fields})

    def test_curated_fields_stay_unchanged(self):
        old = self.record(source_kind="web", status="confirmed", verified_at="2026-12-19",
            date="20.03.2027", distance="15K", link="https://example.com/new",
            registration_url="https://example.com/register", registration_status="open",
            registration_deadline="2027-03-01", previous_start_dates=["2027-03-10"],
            notes="Verified organiser note", sources=["https://example.com/new"])
        stale = self.record(notes="TR İPTAL", status="cancelled")
        got = merge([old], [stale])
        self.assertEqual(len(got), 1)
        self.assertEqual({k:v for k,v in got[0].items() if k not in {"sources","source_identities"}},
                         {k:v for k,v in old.items() if k not in {"sources","source_identities"}})
        self.assertIn(URL, got[0]["sources"])

    def test_renamed_and_rescheduled_edition_with_changed_url(self):
        from scraper import identity
        stale = self.record()
        current = self.record(name="Example Championship", date="20.04.2027",
            location="Bursa", link="https://new.example.org", source_kind="web",
            status="confirmed", source_identities=[list(identity(stale))])
        got = merge([current], [stale, current])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["name"], current["name"])
        self.assertEqual(got[0]["date"], current["date"])

    def test_cleared_date_stays_unknown(self):
        stale = self.record()
        curated = self.record(date="2027 TBC", status="tentative", source_kind="web",
            previous_start_dates=["2027-03-10"], link="https://new.example.org")
        got = merge([curated], [stale])
        self.assertEqual(len(got), 1)
        self.assertIsNone(got[0]["start_date"])
        self.assertEqual(got[0]["status"], "tentative")

    def test_research_remembers_former_tbc_identity(self):
        stale = self.record(date="03.2027 TBC")
        verified = self.record(date="20.03.2027", existing_id=9, status="confirmed",
            link="https://new.example.org", source_kind="web")
        got = merge([stale], [verified], researched=True)
        for _ in range(3):
            got = merge(got, [stale])
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["start_date"], "2027-03-20")
            self.assertEqual(got[0]["id"], 9)

    def test_later_edition_and_new_race_are_added(self):
        current = self.record(source_kind="web", status="confirmed")
        future = self.record(id=10, date="10.03.2028")
        other = self.record(id=11, name="Different Race", date="20.03.2027")
        got = merge([current], [future, other])
        self.assertEqual(len(got), 3)
        self.assertEqual({x["id"] for x in got}, {9, 10, 11})

    def test_unverified_source_can_still_update(self):
        current = self.record()
        later = self.record(date="11.03.2027", distance="21K")
        got = merge([current], [later])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["distance"], "21K")

    def test_manual_and_verified_marker_protected(self):
        for fields in ({"source_kind":"manual"}, {"verified_at":"2026-12-19"}, {"status":"confirmed"}):
            with self.subTest(fields=fields):
                curated = self.record(distance="15K", **fields)
                got = merge([curated],[self.record(distance="5K")])
                self.assertEqual(got[0]["distance"], "15K")

    def test_guard_rejects_lost_or_changed_record(self):
        from scraper import assert_protected_unchanged
        curated = self.record(source_kind="web", status="confirmed")
        with self.assertRaises(ValueError):
            assert_protected_unchanged([curated], [])
        with self.assertRaises(ValueError):
            assert_protected_unchanged([curated], [{**curated,"distance":"wrong"}])

class APIErrorHandling(unittest.TestCase):
    def make_http_error(self, status, code, kind, retry_after=None):
        from io import BytesIO
        from urllib.error import HTTPError
        from email.message import Message
        headers = Message()
        if retry_after is not None: headers["Retry-After"] = str(retry_after)
        body=json.dumps({"error":{"code":code,"type":kind,"message":"DO NOT LOG secret-test-value"}}).encode()
        return HTTPError("https://api.openai.com/v1/responses",status,"test",headers,BytesIO(body))

    def test_quota_fails_immediately_and_safe_message(self):
        from research import request, APIRequestError
        for code in ("credit_balance_exhausted","organization_spend_limit_exceeded","project_spend_limit_exceeded","api_key_spend_limit_exceeded","organization_usage_limit_exceeded","insufficient_quota"):
            with self.subTest(code=code):
                with patch("research.urlopen",side_effect=self.make_http_error(429,code,"insufficient_quota")) as call, patch("research.time.sleep") as sleep:
                    with self.assertRaises(APIRequestError) as err:
                        request("test","fake-key")
                    self.assertIn(code,str(err.exception))
                    self.assertNotIn("secret-test-value",str(err.exception))
                    self.assertEqual(call.call_count,1)
                    sleep.assert_not_called()

    def test_rate_limit_retry_after(self):
        from research import request, APIRequestError
        errors=[self.make_http_error(429,"rate_limit_exceeded","rate_limit_error",30) for _ in range(3)]
        with patch("research.urlopen",side_effect=errors) as call, patch("research.time.sleep") as sleep:
            with self.assertRaises(APIRequestError):request("test","fake-key")
            self.assertEqual(call.call_count,3)
            self.assertEqual([x.args[0] for x in sleep.call_args_list],[30,30])

    def test_unknown_429_fails_closed(self):
        from research import request, APIRequestError
        with patch("research.urlopen",side_effect=self.make_http_error(429,None,None)) as call, patch("research.time.sleep") as sleep:
            with self.assertRaisesRegex(APIRequestError,"code=unknown"):request("test","fake-key")
            self.assertEqual(call.call_count,1)
            sleep.assert_not_called()

    def test_failed_first_group_does_not_send_remaining(self):
        from research import main, APIRequestError
        with patch("research.sys.argv",["research.py","--months","13","--scope","all"]), patch.dict("research.os.environ",{"OPENAI_API_KEY":"fake-key"}), patch("research.load",return_value=[]), patch("research.scrape",return_value=[]), patch("research.job",side_effect=APIRequestError("HTTP 429 quota")) as job, patch("research.write") as write:
            with self.assertRaisesRegex(SystemExit,"Kalan 25 grup atlandı"):main()
            self.assertEqual(job.call_count,1)
            write.assert_not_called()

    def test_api_check_does_not_publish(self):
        from research import main
        with patch("research.sys.argv",["research.py","--api-check"]), patch.dict("research.os.environ",{"OPENAI_API_KEY":"fake-key"}), patch("research.request",return_value=([],{"openai.com"},1)) as request, patch("research.load") as load,patch("research.write") as write:
            main()
            self.assertEqual(request.call_count,1)
            self.assertTrue(request.call_args.kwargs["probe"])
            load.assert_not_called()
            write.assert_not_called()

