"""Exercise scheduler slots and notification delivery without external accounts."""
import http.server
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1]
HELPERS = ROOT / 'root/usr/libexec/yandex-internetometer'
RESULT = '{"ok":true,"phase":"complete","timestamp":"2026-12-02T03:05:00Z","download_mbps":123,"upload_mbps":null,"ping_ms":4,"jitter_ms":1}'


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, PATH=f'{tmp.name}:{os.environ["PATH"]}',
                        YANDEX_INTERNETOMETER_STATE_DIR=tmp.name, RESULT=RESULT)
        self.stub('uci', 'printenv "opt_${3##*.}"')
        self.stub('logger', 'echo "$*" >> logs')

    def stub(self, name, script):
        p = self.root / name
        p.write_text('#!/bin/sh\n' + script + '\n')
        p.chmod(0o755)

    def tick(self, frequency, hour, minute, *calendar):
        # sleep fails after one iteration, allowing deterministic clock changes.
        subprocess.run([HELPERS / 'schedule', frequency, hour, minute, *calendar],
                       env=self.env, cwd=self.root, timeout=3)

    def test_slots(self):
        self.stub('date', 'case "$1" in +%S) echo 00;; *) echo "${DAY:-20261202} 03 05 00";; esac')
        self.stub('sleep', 'exit 1')
        self.stub('yandex-internetometer', 'echo "$*" >> runs; echo "$RESULT"; exit "${BUSY:-0}"')
        self.tick('daily', '04', '05')
        self.tick('hourly', '04', '06')
        self.assertFalse((self.root / 'runs').exists())
        self.env.update(BUSY='1', opt_telegram='1')
        self.tick('hourly', '04', '05')
        self.tick('daily', '03', '05')
        self.assertEqual((self.root / 'runs').read_text(), 'run --json\n')
        self.assertFalse((self.root / 'logs').exists())
        self.assertEqual((self.root / 'schedule-slot').read_text().strip(), '20261202-03-05')

        self.env.update(BUSY='0', DAY='20261203', opt_telegram_chat='45', opt_telegram_token='123:fixture')
        self.stub('curl', """cat > request
printf '%s\\n' "$@" >> request
echo '{"ok":true}'""")
        self.tick('daily', '03', '05')
        self.assertEqual((self.root / 'runs').read_text().splitlines(), ['run --json'] * 2)
        self.assertIn('Ping 4 ms', (self.root / 'request').read_text())
        self.assertFalse((self.root / 'logs').exists())

    def test_calendar(self):
        self.stub('date', 'case "$1" in +%S) echo 00;; *) echo "$CLOCK";; esac')
        self.stub('sleep', 'exit 1')
        self.stub('yandex-internetometer', 'echo "$CLOCK" >> runs; echo "$RESULT"')
        cases = [
            ('weekly', '20261205 03 05 6 05', '0', '01', False),
            ('weekly', '20261206 03 05 0 06', '0', '01', True),
            ('weekly', '20261207 04 05 1 07', '1', '01', False),
            ('monthly', '20260430 03 05 4 30', '1', '31', False),
            ('monthly', '20260531 03 05 0 31', '1', '31', True),
            ('monthly', '20280229 03 05 2 29', '1', '29', True),
        ]
        expected = []
        for mode, clock, weekday, monthday, due in cases:
            self.env['CLOCK'] = clock
            self.tick(mode, '03', '05', weekday, monthday)
            if due:
                expected.append(clock)
            runs = self.root / 'runs'
            self.assertEqual(runs.read_text().splitlines() if runs.exists() else [], expected)

    def test_channels(self):
        received = []

        class Gotify(http.server.BaseHTTPRequestHandler):
            def do_POST(handler):
                body = handler.rfile.read(int(handler.headers['Content-Length'])).decode()
                received.append((handler.path, handler.headers['X-Gotify-Key'], parse_qs(body)))
                handler.send_response(200)
                handler.end_headers()
                handler.wfile.write(b'{"id":42}')

            def log_message(handler, *args):
                pass

        with http.server.HTTPServer(('127.0.0.1', 0), Gotify) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.env.update(REAL_CURL=shutil.which('curl'), opt_telegram='1',
                            opt_telegram_chat='-1007', opt_telegram_token='123:fixture',
                            opt_gotify='1', opt_gotify_token='fixture',
                            opt_gotify_url=f'http://127.0.0.1:{server.server_port}/prefix/')
            self.stub('curl', '''config=$(cat)
case "$config" in
    *api.telegram.org*)
        printf '%s\\n' "$config" "$@" >> telegram
        echo '{"ok":false}';;
    *) printf '%s\\n' "$config" | "$REAL_CURL" "$@";;
esac''')
            try:
                for result in ('{"ok":false}', RESULT):
                    subprocess.run([HELPERS / 'notify'], input=result, text=True, cwd=self.root, env=self.env)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(len(received), 1)
        path, key, form = received[0]
        self.assertEqual((path, key), ('/prefix/message', 'fixture'))
        self.assertIn('↓ 123 Mbps', form['message'][0])
        self.assertNotIn('↑', form['message'][0])
        self.assertIn('chat_id=-1007', (self.root / 'telegram').read_text())
        self.assertIn('bot123:fixture/sendMessage', (self.root / 'telegram').read_text())
        self.assertEqual((self.root / 'logs').read_text().strip(), '-t yandex-internetometer Telegram notification failed')


if __name__ == '__main__':
    unittest.main()
