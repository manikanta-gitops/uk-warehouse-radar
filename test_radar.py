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
                with patch.object(r,"sources",return_value={"DPD":lambda name:[r.dc.replace(self.job(),posted=r.utcnow().isoformat())]}),patch.object(r,"TOKEN","dummy"),patch.object(r,"CHAT","42"),patch.object(r,"tell") as send,patch.object(r.time,"sleep"):
                    r.main("preview");self.assertFalse(r.ROOT.exists())
                    r.main("monitor");r.main("monitor");self.assertEqual(send.call_count,1)
            finally:os.chdir(before)

class Freshness(unittest.TestCase):
    now=r.dt.datetime.fromisoformat("2026-12-23T09:00:00+00:00")
    def check(self,value):
        return r.freshness(r.Job("a","Picker","Leicester","",posted=value),self.now)
    def test_order(self):
        ages=[self.check((self.now-r.dt.timedelta(seconds=n)).isoformat()) for n in (5,120,7200,86400)]
        self.assertEqual(ages,sorted(ages))
        self.assertEqual([a[1] for a in ages],["Posted 5 seconds ago","Posted 2 minutes ago","Posted 2 hours ago","Posted 1 day ago"])
    def test_window(self):
        self.assertTrue(self.check("2026-12-22T09:00:01Z")[2])
        for v in ["2026-12-22T09:00:00Z","bad","","2026-12-23T10:00:00Z","22/12/2026"]:
            self.assertFalse(self.check(v)[2])
    def test_dates(self):
        self.assertEqual(self.check("23/12/2026")[1],"Posted today · time unknown")
        self.assertEqual(self.check("2026-12-23T09:59:59+01:00")[1],"Posted 1 second ago")
        self.assertEqual(r.published_on_page('{"datePosted":"2026-12-23"}'),"2026-12-23")
    def test_cross_source_delivery(self):
        import tempfile,os
        def jobs(name):
            return [r.Job(name,"Picker","Leicester","",posted={"A":"2026-12-23T02:00Z","B":"2026-12-23T08:59Z","C":"","D":"2026-12-01"}[name])]
        with tempfile.TemporaryDirectory() as folder:
            old=os.getcwd()
            try:
                os.chdir(folder)
                with patch.object(r,"sources",return_value=dict.fromkeys("ABCD",jobs)),patch.object(r,"utcnow",return_value=self.now),patch.object(r,"TOKEN","dummy"),patch.object(r,"CHAT","42"),patch.object(r,"tell") as send,patch.object(r.time,"sleep"):
                    r.main("monitor");r.main("monitor")
                    self.assertEqual([c.args[0].splitlines()[0] for c in send.call_args_list],["NEW • B","NEW • A"])
            finally:os.chdir(old)

class Availability(unittest.TestCase):
    now=r.dt.datetime.fromisoformat("2026-12-23T09:00:00+00:00")
    def test_week(self):
        for value in ["2026-12-16T09:00:00Z","16/12/2026","2026-12-22"]:
            self.assertTrue(r.within_week(value,self.now))
        for value in ["2026-12-16T08:59:59Z","15/12/2026","","2026-12-24"]:
            self.assertFalse(r.within_week(value,self.now))
    def test_closed(self):
        for text in ["Position has been filled","Applications are now closed","No longer accepting applications","This job has expired","Vacancy withdrawn"]:
            self.assertTrue(r.closed(text))
        self.assertFalse(r.closed("We may close early once the role is filled by a candidate"))
    def test_deadline(self):
        self.assertTrue(r.expired("2026-12-23T08:59:00Z",self.now))
        self.assertFalse(r.expired("2026-12-23",self.now))
    def test_unavailable(self):
        j=r.Job("a","Picker","Rugby","",detail="https://example.org")
        for code,error in [(404,0),(410,0),(503,1)]:
            with patch("radar.get",side_effect=r.http.HTTPError(j.detail,code,"",{},None)):
                self.assertEqual(r.detail("GXO",j),(None,error))
    def test_status(self):
        with patch("radar.get",return_value='{"status":"FILLED"}'):
            self.assertEqual(r.detail("DPD",r.Job("a","Warehouse","Rugby","",detail="x")),(None,0))

class SitemapChecks(unittest.TestCase):
    @patch("radar.get")
    def test_angard_empty_tail(self,get):
        base="https://www.angardstaffing.co.uk/"
        index="<sitemapindex>"+"".join(f"<sitemap><loc>{base}sitemaps-1-section-jobs-1-sitemap-p{i}.xml</loc></sitemap>" for i in [1,2])+"</sitemapindex>"
        get.side_effect=[index,f"<urlset><url><loc>{base}jobs/mail-sorter-leicester</loc></url></urlset>","<urlset/>"]
        self.assertEqual(len(r.sitemap("Angard")),1)
    @patch("radar.get",return_value="<sitemapindex/>")
    def test_missing_index(self,get):
        with self.assertRaises(ValueError):r.sitemap("Angard")

class AgencyTests(unittest.TestCase):
    def test_cards(self):
        for name,html in {
            "Siamo":'<li class="job_listing active"><a href="https://jobs.siamogroup.com/jobs/a/"><h3>Packer</h3>Location:</span> Coventry<time datetime="2026-12-22">',
            "The Best Connection":'<div class="card job-card"><a href="https://thebestconnection.co.uk/jobs/a/"><h3>Packer</h3><i class="fa-location-dot"></i>Coventry</p>',
            "Blue Arrow":'<h5 class="xs-heading"><a href="/job/a/">Packer</a></h5> Coventry</ul>',
            "Pertemps":'<a href="/job/123/Packer-in-Coventry">'
        }.items():
            with self.subTest(name=name):
                row,=r.agency_cards(name,"Leicester",html)
                self.assertEqual(row[:2],("Packer","Coventry"))
    @patch("radar.get",return_value='<a href="/job/123/Warehouse-Operative-in-London">')
    def test_remote_town(self,get):
        self.assertEqual(r.agency("Pertemps"),[])
    @patch("radar.get",return_value='<html>Search</html>')
    def test_missing_cards(self,get):
        with self.assertRaises(ValueError):r.agency("Blue Arrow")
    def test_dates(self):
        self.assertEqual(r.publication("2026/12/22"),r.publication("2026-12-22"))
        self.assertEqual(r.published_on_page('itemprop="datePosted" content="Tue Dec 22 00:00:00 UTC 2026"'),"2026-12-22")
