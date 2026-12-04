import copy
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from http.server import ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meter import Collector, Store, TZ, describe, make_handler, safe_cell
import datetime as dt


PROXIES = {'Node': {'type': 'Vless'}, 'Local': {'type': 'Direct'}, 'Group': {'type': 'Selector'}}


def conn(id='a', up=0, down=0, node='Node', app='Browser', host='example.com'):
    return {'id': id, 'upload': up, 'download': down, 'chains': [node, 'Group'],
            'metadata': {'host': host, 'process': app, 'processPath': f'/Applications/{app}.app/Contents/MacOS/{app}', 'network': 'tcp'}}


def snapshot(up, down, connections):
    return {'uploadTotal': up, 'downloadTotal': down, 'connections': connections}


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'traffic.sqlite3'
        self.store = Store(self.path)
        self.controller = SimpleNamespace(proxies=PROXIES, version='test', endpoint=('unix', '/test'))
        self.collector = Collector(self.store, self.controller)
        self.t = time.time()

    def tearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    def report(self, **kw):
        return self.store.report(kw.get('period', 'all'), kw.get('scope', 'all'), kw.get('group', 'domain'), kw.get('search', ''), now=kw.get('now', self.t+5))

    def test_baseline_delta_and_unchanged_snapshot(self):
        self.collector.ingest(snapshot(1000, 2000, [conn(up=300, down=500)]), self.t, 1)
        self.collector.ingest(snapshot(1010, 2040, [conn(up=310, down=540)]), self.t+1, 2)
        self.collector.ingest(snapshot(1010, 2040, [conn(up=310, down=540)]), self.t+2, 3)
        data = self.report()
        self.assertEqual(data['selected'], {'upload': 10, 'download': 40})
        self.assertEqual(data['core']['download'], 40)
        self.assertEqual(data['unattributed'], 0)

    def test_new_connections_direct_alias_and_short_lived_residual(self):
        self.collector.ingest(snapshot(0, 0, []), self.t, 1)
        self.collector.ingest(snapshot(30, 150, [conn(up=10, down=40), conn('b', 20, 60, 'Local')]), self.t+1, 2)
        self.assertEqual(self.report(scope='proxy')['selected']['download'], 40)
        self.assertEqual(self.report(scope='direct')['selected']['download'], 60)
        self.assertEqual(self.report()['unattributed'], 50)

    def test_counter_reset_cannot_recount_prior_bytes(self):
        self.collector.ingest(snapshot(100, 200, [conn(up=100, down=200)]), self.t, 1)
        self.collector.ingest(snapshot(110, 220, [conn(up=110, down=220)]), self.t+1, 2)
        self.collector.ingest(snapshot(1, 5, [conn('new', 1, 5)]), self.t+2, 3)
        self.collector.ingest(snapshot(2, 8, [conn('new', 2, 8)]), self.t+3, 4)
        self.assertEqual(self.report()['selected'], {'upload': 11, 'download': 23})
        self.assertEqual(self.report()['gaps'], 1)

    def test_sleep_and_reconnect_establish_new_baselines(self):
        c = self.collector
        c.ingest(snapshot(0, 0, []), self.t, 1)
        c.ingest(snapshot(100, 200, [conn(up=100, down=200)]), self.t+20, 2)
        c.ingest(snapshot(110, 220, [conn(up=110, down=220)]), self.t+21, 3)
        c.previous = None
        c.ingest(snapshot(1000, 2000, [conn(up=1000, down=2000)]), self.t+22, 4)
        c.ingest(snapshot(1010, 2020, [conn(up=1010, down=2020)]), self.t+23, 5)
        self.assertEqual(self.report(now=self.t+25)['selected'], {'upload': 20, 'download': 40})

    def test_durable_history_and_restart_baseline(self):
        self.collector.ingest(snapshot(0, 0, []), self.t, 1)
        self.collector.ingest(snapshot(20, 40, [conn(up=20, down=40)]), self.t+1, 2)
        self.store.flush()
        self.store.db.close()
        self.store = Store(self.path)
        restarted = Collector(self.store, self.controller)
        restarted.ingest(snapshot(500, 800, [conn(up=500, down=800)]), self.t+2, 1)
        restarted.ingest(snapshot(505, 810, [conn(up=505, down=810)]), self.t+3, 2)
        self.assertEqual(self.report()['selected'], {'upload': 25, 'download': 50})

    def test_day_boundary_in_japan_and_search(self):
        midnight = dt.datetime.fromtimestamp(self.t, TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        first = describe(conn(), PROXIES)
        second = describe(conn(app='Editor', host='api.test'), PROXIES)
        self.store.record(midnight-30, [(first, 10, 20)], 10, 20, 1)
        self.store.record(midnight+30, [(second, 30, 40)], 30, 40, 1)
        report = self.report(period='today', now=midnight+120)
        self.assertEqual(report['selected'], {'upload': 30, 'download': 40})
        self.assertEqual(self.report(search='BROWSER', now=midnight+120)['selected']['download'], 20)
        self.assertEqual(self.report(search="' OR 1=1 --")['rows'], [])

    def test_missing_metadata_and_direct_classification(self):
        desc = describe({'metadata': {}, 'chains': []}, PROXIES)
        self.assertEqual(desc['app'], '未识别应用')
        self.assertEqual(desc['route'], 'unknown')
        self.assertEqual(describe(conn(node='Local'), PROXIES)['route'], 'direct')
        self.assertEqual(describe(conn(node='REJECT'), PROXIES)['route'], 'blocked')
        self.assertEqual(describe(conn(node='Unknown'), PROXIES)['route'], 'unknown')

    def test_csv_formula_injection(self):
        for text in ['=cmd()', '+1', '-1', '@SUM(A1)', '  =cmd()', '\tcmd']:
            self.assertTrue(safe_cell(text).startswith("'"))
        self.assertEqual(safe_cell('example.com'), 'example.com')

    def test_pause_resume_excludes_paused_traffic(self):
        c = self.collector
        c.ingest(snapshot(0, 0, []), self.t, 1)
        c.ingest(snapshot(10, 20, [conn(up=10, down=20)]), self.t+1, 2)
        c.set_paused(True)
        c.ingest(snapshot(500, 800, [conn(up=500, down=800)]), self.t+2, 3)
        self.assertEqual(c.live()['status'], 'paused')
        self.assertEqual(c.live()['active'], [])
        c.set_paused(False)
        c.ingest(snapshot(600, 900, [conn(up=600, down=900)]), self.t+3, 4)
        c.ingest(snapshot(605, 910, [conn(up=605, down=910)]), self.t+4, 5)
        self.assertEqual(self.report()['selected'], {'upload': 15, 'download': 30})


class HTTPTests(unittest.TestCase):
    def setUp(self):
        AccountingTests.setUp(self)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), http.client.HTTPConnection)
        self.port = self.server.server_address[1]
        self.server.RequestHandlerClass = make_handler(self.store, self.collector, self.port, 'test-control-token')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        AccountingTests.tearDown(self)

    def get(self, path, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        c.request('GET', path, headers={'Host': host} if host else {})
        r = c.getresponse()
        result = r.status, dict(r.getheaders()), r.read()
        c.close()
        return result

    def test_api_validation_export_and_static_boundary(self):
        desc = describe(conn(host='=formula.test'), PROXIES)
        self.store.record(self.t, [(desc, 12, 45)], 12, 45, 1)
        status, _, body = self.get('/api/stats?group=domain&scope=proxy')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['selected']['download'], 45)
        self.assertEqual(self.get('/api/stats?group=sqlite_master')[0], 400)
        self.assertEqual(self.get('/data/traffic.sqlite3')[0], 404)
        self.assertEqual(self.get('/api/stats', 'attacker.test')[0], 403)
        status, headers, body = self.get('/api/export?scope=proxy')
        self.assertEqual(status, 200)
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertIn("'=formula.test", body.decode('utf-8-sig'))
        self.assertEqual(self.get('/')[0], 200)

    def test_native_control_requires_token_and_loopback_host(self):
        def post(path, token='', host=None):
            c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
            headers = {'X-FlowMeter-Control': token}
            if host:
                headers['Host'] = host
            c.request('POST', path, headers=headers)
            response = c.getresponse()
            status, body = response.status, response.read()
            c.close()
            return status, body
        self.assertEqual(post('/api/pause')[0], 403)
        self.assertEqual(post('/api/pause', 'bad-token')[0], 403)
        self.assertEqual(post('/api/pause', 'test-control-token', 'attacker.test')[0], 403)
        status, body = post('/api/pause', 'test-control-token')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['status'], 'paused')
        self.assertEqual(post('/api/resume', 'test-control-token')[0], 200)
        self.assertFalse(self.collector.paused.is_set())


if __name__ == '__main__':
    unittest.main()
