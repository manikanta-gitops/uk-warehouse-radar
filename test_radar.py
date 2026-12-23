import json
import unittest
from unittest.mock import patch,MagicMock
import radar as r

class Tests(unittest.TestCase):
    def job(self):
        return r.Job("A","Part Time Warehouse Operative","Leicester","https://example.org/one")
    def test_area(self):
        for town in ("LE3 8DX","Rugby","Hinckley","Coventry","LE67 1LA","Lutterworth"):
            self.assertTrue(r.matches("Warehouse operative",town))
        self.assertFalse(r.matches("Warehouse operative","London"))
    def test_avoid(self):
        for t in ("Warehouse Manager","Data Warehouse Engineer","Amazon picker","Delivery driver"):
            self.assertFalse(r.matches(t,"Leicester"))
    def test_hourly(self):
        j=self.job().enrich("£2 billion company. £12.71 per hour. 30 or 20 Hours Per Week 17:00 - 21:00")
        self.assertIn("£12.71",j.pay);self.assertNotIn("billion",j.pay)
        self.assertIn("30 or 20",j.hours);self.assertIn("17:00",j.hours)
    def test_new_change_return(self):
        log=[]; state={};j=self.job()
        def run(rows,full=True):r.update(state,rows,lambda j,e:log.append(e),full)
        run([j]);run([j]);run([],False);run([],False);run([j])
        j.pay="£15";run([j]);run([]);run([j]);run([]);run([]);run([j])
        self.assertEqual(log,["NEW","UPDATED","BACK IN RESULTS"])
    def test_failed_send(self):
        state={}; j=self.job()
        with self.assertRaises(OSError):r.update(state,[j],MagicMock(side_effect=OSError))
        self.assertNotIn(j.key,state)
        self.assertEqual(r.update(state,[j],MagicMock()),1)
    def test_partial_details(self):
        state={};j=self.job();j.pay="£14";r.update(state,[j],MagicMock())
        j.pay="";self.assertEqual(r.update(state,[j],MagicMock(),False),0)
        j.pay="£14";self.assertEqual(r.update(state,[j],MagicMock()),0)
    @patch("radar.get")
    def test_pages(self,get):
        get.side_effect=[json.dumps(dict(offset=i,totalFound=2,content=[dict(id=str(i),name="Picker",location=dict(city="Leicester",country="gb"))])) for i in [0,1]]
        self.assertEqual(len(r.board("DPD")),2)
    @patch("radar.get",return_value='<urlset><url><loc>https://jobs.gxo.com/job/Rugby-Warehouse-Operative-ENG/123/</loc></url></urlset>')
    def test_map(self,get):self.assertEqual(len(r.sitemap("GXO")),1)
    @patch.dict("os.environ",{"REED_API_KEY":"abc"})
    @patch("radar.get")
    def test_reed(self,get):
        get.return_value=json.dumps({"results":[dict(jobId=1,jobTitle="Parcel sorter",locationName="Leicester",jobUrl="https://example.com",employerName="Depot",jobDescription="£14 per hour")]})
        self.assertEqual(len(r.broker("Reed")),1)
    @patch.dict("os.environ",{"ADZUNA_APP_ID":"a","ADZUNA_APP_KEY":"b"})
    @patch("radar.get")
    def test_adzuna(self,get):
        get.return_value=json.dumps({"results":[dict(id="1",title="Picker",location={"display_name":"Coventry"},redirect_url="https://example.com",company={"display_name":"Depot"},description="day",created="2026-11-12")]})
        self.assertEqual(len(r.broker("Adzuna")),1)
    @patch.object(r,"CHAT","42")
    @patch.object(r,"TOKEN","dummy")
    @patch("radar.http.urlopen")
    def test_telegram(self,post):
        post.return_value.__enter__.return_value.read.return_value=b'{"ok":true}'
        r.tell("£15")
        self.assertIn(b"chat_id=42",post.call_args.args[1])
    @patch("radar.get",return_value='£13.89 per hour <h2>Similar jobs</h2> £13.47/hr')
    def test_no_salary_leak(self,get):
        j=self.job();j.detail="https://example.org"
        self.assertNotIn("13.47",r.detail("Staffline",j)[0].pay)
    @patch("radar.get",return_value='{"validThrough":"2000-01-01"}')
    def test_expired(self,get):
        j=self.job();j.detail="https://example.org"
        self.assertIsNone(r.detail("Staffline",j)[0])
    def test_persistence(self):
        import tempfile,os
        with tempfile.TemporaryDirectory() as folder:
            before=os.getcwd()
            try:
                os.chdir(folder)
                with patch.object(r,"sources",return_value={"DPD":lambda name:[self.job()]}),patch.object(r,"TOKEN","dummy"),patch.object(r,"CHAT","42"),patch.object(r,"tell") as send,patch.object(r.time,"sleep"):
                    r.main("preview");self.assertFalse(r.ROOT.exists())
                    r.main("monitor");r.main("monitor");self.assertEqual(send.call_count,1)
            finally:os.chdir(before)
