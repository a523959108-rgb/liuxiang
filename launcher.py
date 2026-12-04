#!/usr/bin/env python3
"""Start or stop this copy of the local dashboard without keeping Terminal open."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:18797'
INSTANCE = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def health():
    try:
        with OPENER.open(URL + '/api/health', timeout=2) as response:
            data = json.load(response)
        if data.get('app') == 'proxy-meter' and data.get('instance') == INSTANCE:
            return data
    except (OSError, ValueError, urllib.error.URLError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--no-open', action='store_true')
    args = parser.parse_args()
    running = health()
    if args.stop:
        if running:
            os.kill(running['pid'], signal.SIGTERM)
            for _ in range(50):
                if not health():
                    print('流向已停止采集，历史记录已保留。')
                    return
                time.sleep(0.2)
            raise SystemExit('采集器仍在退出，请稍后重试。')
        print('此目录的采集器当前没有运行。')
        return
    if not running:
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', 18797)) == 0:
                raise SystemExit('18797 端口已被其他程序占用，请先关闭占用程序。')
        os.umask(0o077)
        data = ROOT / 'data'
        data.mkdir(exist_ok=True)
        log_path = data / 'collector.log'
        if log_path.exists() and log_path.stat().st_size > 2 * 1024 * 1024:
            log_path.replace(data / 'collector.previous.log')
        with log_path.open('ab') as log:
            child = subprocess.Popen([sys.executable, str(ROOT / 'meter.py')], cwd=ROOT,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        for _ in range(60):
            if health():
                break
            if child.poll() is not None:
                raise SystemExit('启动失败，请查看 data/collector.log。')
            time.sleep(0.2)
        else:
            raise SystemExit('启动超时，请查看 data/collector.log。')
    print('流向正在后台采集：' + URL)
    print('可以关闭此终端窗口。关闭网页也不会停止采集。')
    print('电脑重启后，请再次双击「启动流向.command」。')
    if not args.no_open:
        webbrowser.open(URL)


if __name__ == '__main__':
    main()
