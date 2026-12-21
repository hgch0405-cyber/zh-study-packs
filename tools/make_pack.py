#!/usr/bin/env python3
"""주간 학습팩(zip) 생성기.

사용법:  python3 tools/make_pack.py content/week01.json packs/
결과:    packs/<id>.zip  (pack.json + audio/*.mp3)

각 항목마다 4개 음성을 만든다:
  <id>_w.mp3  중국어 단어      <id>_wk.mp3  단어 한국어 뜻
  <id>_s.mp3  중국어 예문      <id>_sk.mp3  예문 한국어 뜻
모든 mp3 는 24kHz/48kbps/mono CBR 로 통일해서, 앱이 파일을 이어 붙여
하나의 긴 트랙으로 재생할 수 있게 한다(화면이 꺼져도 끊기지 않게).
"""
import asyncio, json, os, ssl, subprocess, sys, tempfile, zipfile

import edge_tts
import edge_tts.communicate as _c

ZH_VOICE = os.environ.get("ZH_VOICE", "zh-CN-XiaoxiaoNeural")
KO_VOICE = os.environ.get("KO_VOICE", "ko-KR-SunHiNeural")
ZH_RATE = os.environ.get("ZH_RATE", "-10%")   # 중국어는 살짝 느리게
BYTES_PER_SEC = 48000 // 8                    # 48kbps CBR

ca = os.environ.get("SSL_CERT_FILE") or ("/root/.ccr/ca-bundle.crt" if os.path.exists("/root/.ccr/ca-bundle.crt") else None)
if ca:
    _c.SSL_CTX = ssl.create_default_context(cafile=ca)
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")


def normalize(src, dst):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", src, "-ar", "24000", "-ac", "1",
                    "-c:a", "libmp3lame", "-b:a", "48k", "-write_xing", "0", "-id3v2_version", "0",
                    "-map_metadata", "-1", dst], check=True)


async def tts(text, voice, rate, out):
    for attempt in range(4):
        try:
            await edge_tts.Communicate(text, voice, rate=rate, proxy=PROXY).save(out)
            if os.path.getsize(out) > 0:
                return
        except Exception as e:  # 네트워크 오류 재시도
            err = e
        await asyncio.sleep(1 + attempt * 2)
    raise RuntimeError(f"TTS 실패: {text} ({err if 'err' in dir() else ''})")


async def main(src, outdir):
    pack = json.load(open(src, encoding="utf-8"))
    tmp = tempfile.mkdtemp()
    files = {}
    jobs = []
    for it in pack["items"]:
        for suf, text, voice, rate in (("w", it["zh"], ZH_VOICE, ZH_RATE), ("wk", it["ko"], KO_VOICE, "+0%"),
                                       ("s", it["ex_zh"], ZH_VOICE, ZH_RATE), ("sk", it["ex_ko"], KO_VOICE, "+0%")):
            name = f"{it['id']}_{suf}.mp3"
            jobs.append((name, text, voice, rate))
    sem = asyncio.Semaphore(6)

    async def run(job):
        name, text, voice, rate = job
        async with sem:
            raw = os.path.join(tmp, "raw_" + name)
            await tts(text, voice, rate, raw)
            out = os.path.join(tmp, name)
            normalize(raw, out)
            files[name] = out
            print("  ✓", name, text)

    await asyncio.gather(*(run(j) for j in jobs))

    # 무음 0.25초 (재생 간격용)
    sil = os.path.join(tmp, "silence.mp3")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "0.25", "-c:a", "libmp3lame", "-b:a", "48k", "-write_xing", "0",
                    "-id3v2_version", "0", sil], check=True)
    files["silence.mp3"] = sil

    pack["audio"] = {n: round(os.path.getsize(p) / BYTES_PER_SEC, 3) for n, p in files.items()}
    pack["format"] = 1
    os.makedirs(outdir, exist_ok=True)
    zpath = os.path.join(outdir, f"{pack['id']}.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as z:
        z.writestr("pack.json", json.dumps(pack, ensure_ascii=False, indent=1))
        for n, p in sorted(files.items()):
            z.write(p, "audio/" + n)
    print("완료:", zpath, f"({os.path.getsize(zpath)//1024} KB, {len(pack['items'])}개 항목)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
