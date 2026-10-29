import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fbn.dashboard.captured_tasks import Engine
from fbn.app.server import make_server


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=Engine(Path(self.tmp.name)/"local",Path(self.tmp.name)/"none",Path(self.tmp.name)/"no-helper")
        self.server=make_server(self.engine,port=0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url=f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()

    def request(self,path,body=None,method="POST",headers=None):
        args={"headers":headers or {}}
        if body is not None:
            args.update(data=json.dumps(body).encode(),method=method)
            args["headers"]={"Content-Type":"application/json",**args["headers"]}
        with urlopen(Request(self.url+path,**args)) as response:
            return response.status,json.loads(response.read())

    def test_browser_data_write_reload_and_export_contract(self):
        code,data=self.request("/api/data?mode=synthetic")
        self.assertEqual(code,200);self.assertEqual(len(data["sessions"]),6)
        task=data["tasks"][0]
        self.request(f'/api/tasks/{task["id"]}/feedback',{"mode":"synthetic","category":"coding","outcome":"accepted","corrections":0},method="PUT")
        _,saved=self.request("/api/data?mode=synthetic")
        self.assertEqual(saved["tasks"][0]["feedback"]["outcome"],"accepted")
        _,export=self.request("/api/export?mode=synthetic")
        self.assertEqual(export["mode"],"synthetic")
        self.assertNotIn("project",json.dumps(export))
        self.assertNotIn("events",json.dumps(export))

    def test_cross_origin_and_private_file_access_rejected(self):
        with self.assertRaises(HTTPError) as err:
            self.request("/api/split",{},headers={"Origin":"https://example.org"})
        self.assertEqual(err.exception.code,403)
        with self.assertRaises(HTTPError) as err:
            self.request("/../data/local/fbn.sqlite3")
        self.assertEqual(err.exception.code,404)

    def test_invalid_date_and_feedback_return_explained_errors(self):
        with self.assertRaises(HTTPError) as err:
            self.request("/api/refresh",{"start":"not-a-date"})
        self.assertEqual(err.exception.code,400)
        with self.assertRaises(HTTPError) as err:
            self.request("/api/tasks/missing/feedback",{},method="PUT")
        self.assertEqual(err.exception.code,400)

    def test_observatory_http_reads_feedback_from_tracking_and_writes_back(self):
        _,tracking=self.request("/api/data?mode=synthetic")
        task=tracking["tasks"][0]
        self.request(f'/api/tasks/{task["id"]}/feedback',{"mode":"synthetic","category":"research",
                     "outcome":"accepted","corrections":1,"experience_score":8},method="PUT")
        _,dashboard=self.request("/api/observatory?mode=synthetic")
        row=next(t for t in dashboard["tasks"] if t["id"]==task["id"])
        self.assertEqual(row["feedback"]["experience_score"],8)
        self.assertEqual(row["feedback"]["outcome"],"accepted")
        self.request(f'/api/tasks/{task["id"]}/feedback',dict(row["feedback"],mode="synthetic",experience_score=9),method="PUT")
        _,reloaded=self.request("/api/data?mode=synthetic")
        self.assertEqual(reloaded["tasks"][0]["feedback"]["experience_score"],9)
        self.assertEqual(reloaded["tasks"][0]["feedback"]["category"],"research")
        _,actual=self.request("/api/observatory")
        self.assertEqual(actual["tasks"],[])

    def test_folder_review_persists_without_importing_usage(self):
        folder=Path(self.tmp.name)/"summaries"
        folder.mkdir()
        source=folder/"session-one.json"
        original=json.dumps({"schema":"fbn-session-summary-1","summary_id":"one","revision":1})
        source.write_text(original)
        _,config=self.request('/api/batch-review/config')
        headers={'X-Review-Token':config['token']}
        with self.assertRaises(HTTPError) as err:
            self.request('/api/batch-review/open-folder',{'folder':str(folder)})
        self.assertEqual(err.exception.code,403)
        _,batch=self.request('/api/batch-review/open-folder',{'folder':str(folder)},headers=headers)
        _,document=self.request('/api/batch-review/document/session-one.json?batch_id='+batch['batch_id'])
        self.request('/api/batch-review/review',dict(batch_id=batch['batch_id'],file=source.name,
                     source_sha256=document['sha256'],will_use=True,happy_with_work='neutral',worked_score=4),headers=headers)
        _,again=self.request('/api/batch-review/open-folder',{'folder':str(folder)},headers=headers)
        self.assertEqual(again['result']['reviews'][source.name]['happy_with_work'],'neutral')
        self.assertEqual(source.read_text(),original)
        self.assertEqual(self.request('/api/data')[1]['sessions'],[])
        with self.assertRaises(HTTPError) as err:
            self.request('/api/batch-review/review',{},headers={**headers,'Origin':'https://example.org'})
        self.assertEqual(err.exception.code,403)
        for path in ('/batch-review/index.html','/batch-review/panel.html','/batch-review/review.js','/batch-review/review.css','/task-analytics.html','/task-analytics/task-analytics.js','/task-analytics/task-analytics.css'):
            with urlopen(self.url+path) as response:
                self.assertEqual(response.status,200)

    def test_both_modes_and_all_six_dashboard_pages_are_served(self):
        for path in ("/","/workflow.html","/plugin.html","/batch-review/index.html","/task-analytics.html","/observatory/index.html","/observatory/01-task-atlas.html",
                     "/observatory/02-interaction-lens.html","/observatory/03-value-frontier.html",
                     "/observatory/04-comparison-lab.html","/observatory/05-plugin-companion.html",
                     "/observatory/06-community-experience.html"):
            with urlopen(self.url+path) as response:
                self.assertEqual(response.status,200)
                body = response.read()
                self.assertTrue(b'/modes.js' in body or b'/redirect.js' in body)
        for path in ("/modes.js", "/modes.css", "/workflow.css", "/redirect.js",
                     "/dashboard/dashboard.js", "/dashboard/dashboard.css", "/observatory/assets/dashboard.js"):
            with urlopen(self.url+path) as response:
                self.assertEqual(response.status,200)

    def test_custom_workspace_keeps_summary_and_analytics_state_isolated(self):
        _, config = self.request("/api/task-analytics/config")
        self.assertTrue(Path(config["library_input_dir"]).is_relative_to(self.engine.local.resolve()))
        self.assertTrue(Path(config["analytics_output_dir"]).is_relative_to(self.engine.local.resolve()))



if __name__=="__main__":
    unittest.main()
