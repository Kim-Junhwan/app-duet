"""테스트하는 동안 앱이 어디에 연결했는지 0.5초마다 기록한다. 목 빌드가 운영, 개발 서버를 부르는지 보기 위해서다.

  netwatch.py ios <시뮬레이터 UDID> <앱 폴더 이름(X.app)> <기록 파일>
  netwatch.py android <시리얼> <앱 ID> <기록 파일>

막지 않고 보기만 한다. 0.5초 사이에 열고 닫힌 연결은 놓칠 수 있다. 분류는 classify() 가 하고 logs.py 가 부른다.
"""
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time

INTERVAL = 0.5
GAP = 3000   # 같은 주소가 이만큼(ms) 안 보이다가 다시 보이면 새 연결로 적는다


# ---- 기록 ----

def run(*cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace").stdout


def watch_ios(udid, app, emit):
    """시뮬레이터 앱은 이 Mac 의 프로세스다. 웹뷰(WKWebView)의 통신은 따로 도는 WebKit 프로세스가 맡아 함께 본다."""
    while True:
        rows = [line.split(None, 2) for line in run("ps", "-axo", "pid=,ppid=,command=").splitlines()]
        rows = [r for r in rows if len(r) == 3]
        roots = {r[0] for r in rows if r[2].startswith("launchd_sim ") and udid in r[2]}
        pids = {}
        for pid, parent, command in rows:
            if parent in roots:
                if "/%s/" % app in command:
                    pids[pid] = "앱"
                elif "com.apple.WebKit.Networking" in command:
                    pids[pid] = "웹뷰"
        if pids:
            pid = ""
            # p: 프로세스, P: TCP 나 UDP, n: 주소, T: TCP 상태
            for line in run("lsof", "-nP", "-a", "-p", ",".join(pids), "-i", "-F", "pPnT").splitlines():
                if line[0] == "p":
                    pid = line[1:]
                elif line[0] == "P":
                    proto, remote = line[1:], ""
                elif line[0] == "n":
                    remote = line[1:].partition("->")[2]
                    if remote and proto == "UDP":
                        emit(pids[pid], proto, *split(remote))
                elif line.startswith("TST=") and remote and line[4:] in ("ESTABLISHED", "SYN_SENT"):
                    emit(pids[pid], proto, *split(remote))
        time.sleep(INTERVAL)


def split(address):
    host, _, port = address.rpartition(":")
    return host.strip("[]").partition("%")[0], int(port) if port.isdigit() else 0


def decode(address):
    """/proc/net 의 16진수 주소. 4바이트마다 순서가 뒤집혀 있다."""
    host, port = address.split(":")
    raw = b"".join(bytes.fromhex(host[i:i + 8])[::-1] for i in range(0, len(host), 8))
    ip = ipaddress.ip_address(raw)
    return str(getattr(ip, "ipv4_mapped", None) or ip), int(port, 16)


def watch_android(serial, app, emit):
    """기기 안의 연결 표에서 앱의 사용자 번호(uid)로 고른다. 웹뷰도 같은 uid 다."""
    m = re.search(r"^package:%s uid:(\d+)" % re.escape(app), run("adb", "-s", serial, "shell", "pm list packages -U " + app).replace("\r", ""), re.M)
    if not m:
        sys.exit("앱의 uid 를 알 수 없습니다: " + app)
    loop = "while :; do for f in tcp tcp6 udp udp6; do echo =$f; cat /proc/net/$f; done; sleep %s; done" % INTERVAL
    p = subprocess.Popen(["adb", "-s", serial, "shell", loop], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="ascii", errors="replace")
    children.append(p)
    proto = ""
    for line in p.stdout:
        if line.startswith("="):
            proto = line[1:4].upper()
            continue
        f = line.split()
        if len(f) > 7 and f[7] == m.group(1):
            ip, port = decode(f[2])
            # 01 연결됨, 02 연결 중. UDP 는 상대를 정한 것만 상대 주소가 있다
            if port and (proto == "UDP" or f[3] in ("01", "02")):
                emit("앱", proto, ip, port)


children = []


def main():
    kind, device, app, path = sys.argv[1:5]

    def stop(*_):
        for c in children:
            c.kill()
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    parent = os.getppid()
    with open(path, "a", encoding="utf-8", buffering=1) as out:
        def emit(who, proto, ip, port):
            if os.getppid() != parent:   # 실행 스크립트가 강제로 끝났다
                stop()
            out.write(json.dumps({"at": time.time() * 1000, "who": who, "proto": proto, "ip": ip, "port": port}, ensure_ascii=False) + "\n")
        {"ios": watch_ios, "android": watch_android}[kind](device, app, emit)


# ---- 분류 ----

def local(ip):
    try:
        a = ipaddress.ip_address(ip)
        return a.is_loopback or a.is_unspecified
    except ValueError:
        return False


def resolve(hosts):
    """{IP: 도메인}, [찾지 못한 도메인]"""
    out, missing = {}, []
    for h in hosts:
        try:
            for info in socket.getaddrinfo(h, None):
                out.setdefault(info[4][0], h)
        except OSError:
            missing.append(h)
    return out, missing


def classify(rows, hosts):
    """기록을 (연결 목록, 찾지 못한 도메인) 으로 정리한다. 목 서버(이 기기 안) 연결은 뺀다.
    연결: {at, who, proto, ip, port, host}. host 는 실제 서버 목록에 있는 것만 있다."""
    ips, missing = resolve(hosts)
    found, last = [], {}
    for r in rows:
        if local(r["ip"]) or r["port"] == 53:   # 53 은 도메인의 IP 를 묻는 것(DNS)
            continue
        key = (r["who"], r["proto"], r["ip"], r["port"])
        if r["at"] - last.get(key, float("-inf")) > GAP:
            found.append(dict(r, host=ips.get(r["ip"])))
        last[key] = r["at"]
    return found, missing


if __name__ == "__main__":
    main()
