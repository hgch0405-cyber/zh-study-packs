#!/usr/bin/env python3
"""매일 학습팩 자동 생성.

  python3 tools/daily.py next            다음 일차 번호, 오늘 주제, 이미 쓴 단어 출력
  python3 tools/daily.py build FILE.txt  FILE(한 줄에 한 항목) → 팩 생성 → packs 브랜치·main 에 push

FILE.txt 형식 (구분자 |, 7칸):
  분류|중국어|병음|한국어 뜻|중국어 예문|예문 병음|예문 한국어 뜻
"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
KEEP = 14                 # packs 브랜치에 남겨 둘 최근 팩 수 (저장소 용량 관리)
MIN_ITEMS, MAX_ITEMS = 72, 90

BIZ = ["견적·가격 협상", "주문·계약 조건", "샘플·제품 개발", "생산 관리·납기", "품질 검사·불량 유형",
       "클레임·배상·재작업", "포장·라벨·쉬핑마크", "물류·선적·포워더", "통관·수출 서류", "결제·은행·환율",
       "세무·발표·회계", "공장 방문·미팅", "위챗 업무 메시지 표현", "전화·이메일 업무 표현",
       "원자재·재질·가공 방식", "접대·회식·관계 표현"]
LIFE = ["식당·음식 주문", "택시·지하철·고속철", "쇼핑·타오바오·반품", "병원·약국", "은행·휴대폰·인터넷",
        "집 구하기·생활 수리", "날씨·일상 대화", "비자·관공서·경찰서", "호텔·출장 숙소", "숫자·시간·날짜 표현",
        "감정·칭찬·사과 표현", "택배·배달"]


def sh(*a, cwd=ROOT, check=True):
    return subprocess.run(a, cwd=cwd, check=check, text=True, capture_output=True).stdout.strip()


def day_files():
    return sorted(glob.glob(os.path.join(CONTENT, "day*.json")))


def used_words():
    s = []
    for f in day_files():
        s += [it["zh"] for it in json.load(open(f, encoding="utf-8"))["items"]]
    return s


def next_day():
    nums = [int(re.findall(r"\d+", os.path.basename(f))[0]) for f in day_files()]
    return max(nums, default=0) + 1


def cmd_next():
    n = next_day()
    print(f"DAY={n}")
    print(f"업무 주제(약 50개): {BIZ[(n - 2) % len(BIZ)]}")
    print(f"생활 주제(약 30개): {LIFE[(n - 2) % len(LIFE)]}")
    print(f"출력 파일: /tmp/day{n:03d}.txt  ({MIN_ITEMS}~{MAX_ITEMS}줄, 목표 80줄)")
    print("이미 쓴 단어(중복 금지): " + "、".join(used_words()))


def cmd_build(path):
    n = next_day()
    used = set(used_words())
    items, errs, seen = [], [], set()
    for ln, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        c = [x.strip() for x in line.split("|")]
        if len(c) != 7 or not all(c):
            errs.append(f"{ln}줄: 7칸이 아님 → {line[:40]}")
            continue
        if c[1] in used or c[1] in seen:
            print(f"  (중복 제외) {c[1]}")
            continue
        seen.add(c[1])
        items.append(dict(id=f"d{n:03d}-{len(items) + 1:02d}", cat=c[0], zh=c[1], py=c[2], ko=c[3],
                          ex_zh=c[4], ex_py=c[5], ex_ko=c[6]))
    if errs:
        sys.exit("형식 오류:\n" + "\n".join(errs))
    if not MIN_ITEMS <= len(items) <= MAX_ITEMS:
        sys.exit(f"항목 수 {len(items)}개 — {MIN_ITEMS}~{MAX_ITEMS}개가 되도록 추가/삭제 후 다시 실행")

    biz, life = BIZ[(n - 2) % len(BIZ)], LIFE[(n - 2) % len(LIFE)]
    pack = {"id": f"day{n:03d}", "title": f"{n}일차 · {biz} / {life}", "date": datetime.date.today().isoformat(),
            "items": items}
    cfile = os.path.join(CONTENT, f"day{n:03d}.json")
    json.dump(pack, open(cfile, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    out = tempfile.mkdtemp()
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_pack.py"), cfile, out], check=True)
    publish(os.path.join(out, f"{pack['id']}.zip"), pack)

    # main 브랜치에 원본 JSON 저장
    ensure_identity(ROOT)
    sh("git", "add", cfile)
    sh("git", "commit", "-m", f"{n}일차 학습팩 ({len(items)}개)")
    push(ROOT, "HEAD:main")
    print(f"완료: {pack['title']} ({len(items)}개)")


def ensure_identity(cwd):
    if not sh("git", "config", "user.email", cwd=cwd, check=False):
        sh("git", "config", "user.email", "packs-bot@users.noreply.github.com", cwd=cwd)
        sh("git", "config", "user.name", "packs-bot", cwd=cwd)


def push(cwd, ref, force=False, url=None):
    url = url or sh("git", "remote", "get-url", "origin")
    for i in range(4):
        r = subprocess.run(["git", "push"] + (["--force"] if force else []) + [url, ref], cwd=cwd,
                           text=True, capture_output=True)
        if r.returncode == 0:
            return
        if not force and "fetch first" in r.stderr + r.stdout:  # main 이 앞서 있으면 rebase
            sh("git", "pull", "--rebase", "--depth", "50", "origin", "main", cwd=cwd, check=False)
        import time; time.sleep(2 ** i * 2)
    sys.exit("push 실패:\n" + r.stderr)


def publish(zpath, pack):
    """packs 브랜치 = 최근 KEEP 개 팩 + index.json, 한 개의 커밋으로 강제 push (저장소가 커지지 않게)."""
    tmp = tempfile.mkdtemp()
    if subprocess.run(["git", "fetch", "--depth", "1", "origin", "packs"], cwd=ROOT,
                      capture_output=True).returncode == 0:
        subprocess.run(f"git archive FETCH_HEAD | tar -x -C {tmp}", shell=True, cwd=ROOT, check=True)
    idx_path = os.path.join(tmp, "index.json")
    idx = json.load(open(idx_path, encoding="utf-8")) if os.path.exists(idx_path) else {"packs": []}
    fname = f"{pack['id']}.zip"
    shutil.copy(zpath, os.path.join(tmp, fname))
    meta = json.loads(subprocess.run(["unzip", "-p", zpath, "pack.json"], capture_output=True, text=True).stdout)
    a = meta["audio"]
    sec = sum(2 * a[f"{i['id']}_w.mp3"] + a[f"{i['id']}_wk.mp3"] + 2 * a[f"{i['id']}_s.mp3"] + a[f"{i['id']}_sk.mp3"] + 5.75
              for i in meta["items"])
    idx["packs"] = [p for p in idx["packs"] if p["id"] != pack["id"]]
    idx["packs"].append({"id": pack["id"], "title": pack["title"], "file": fname, "items": len(pack["items"]),
                         "minutes": round(sec / 60), "date": pack.get("date", ""), "size": os.path.getsize(zpath)})
    idx["packs"].sort(key=lambda p: p["date"] + p["id"])
    for old in idx["packs"][:-KEEP]:
        f = os.path.join(tmp, old["file"])
        if os.path.exists(f):
            os.remove(f)
    idx["packs"] = idx["packs"][-KEEP:]
    idx["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
    json.dump(idx, open(idx_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    url = sh("git", "remote", "get-url", "origin")
    sh("git", "init", "-q", "-b", "packs", cwd=tmp)
    ensure_identity(tmp)
    sh("git", "add", "-A", cwd=tmp)
    sh("git", "commit", "-qm", f"packs: {pack['id']}", cwd=tmp)
    push(tmp, "HEAD:packs", force=True, url=url)
    purge_mirror()


def purge_mirror():
    """중국용 미러(jsDelivr)의 index.json 캐시 비우기 (실패해도 무시)."""
    import urllib.request, ssl
    ca = "/root/.ccr/ca-bundle.crt"
    ctx = ssl.create_default_context(cafile=ca) if os.path.exists(ca) else None
    for f in ("index.json",):
        try:
            urllib.request.urlopen(f"https://purge.jsdelivr.net/gh/hgch0405-cyber/zh-study-packs@packs/{f}", timeout=20, context=ctx).read()
            print("미러 캐시 갱신:", f)
        except Exception as e:
            print("미러 캐시 갱신 실패(무시):", e)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "next":
        cmd_next()
    elif len(sys.argv) >= 3 and sys.argv[1] == "build":
        cmd_build(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "publish":   # 기존 팩 zip 을 packs 브랜치에 올리기
        z = sys.argv[2]
        meta = json.loads(subprocess.run(["unzip", "-p", z, "pack.json"], capture_output=True, text=True).stdout)
        publish(z, meta)
    else:
        sys.exit(__doc__)
