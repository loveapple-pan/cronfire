import json, subprocess, sys, unittest
class TestJsonCli(unittest.TestCase):
    def test_json_output(self):
        out=subprocess.run([sys.executable,"-m","cronfire","30 2 * * *","--after","2026-03-07T00:00:00","--tz","America/New_York","--count","2","--json"],capture_output=True,text=True)
        self.assertEqual(out.returncode,0)
        data=json.loads(out.stdout)
        self.assertEqual(data[1]["status"],"gap-shifted")
        self.assertEqual(data[1]["instant"],"2026-03-08T03:30:00-04:00")
if __name__=="__main__": unittest.main()
