# -*- coding: utf-8 -*-
"""핼리팩스 폭발(1917) 롱폼(심층편) 수작업 대본 -> facts_db 소스 항목 + deep_db.json[<번호>] 저장.
사실 근거: en.wikipedia Halifax Explosion / SS Mont-Blanc / SS Imo / Vince Coleman (train dispatcher), allthatsinteresting, historiqly"""
import json, sys, time, re
sys.path.insert(0, ".")
import anim_info as A

S = []
def sec(title, narr, kws, qs, recap, anim=None):
    S.append({"title": title, "narration": narr, "keywords": [{"sentence": a, "text": b} for a, b in kws], "kw_manual": True,
              "recap": recap, "image_queries": qs, "angle": "직접 입력", "locked": True, **({"anim": anim} if anim else {})})

sec("폭발 전날의 항구",
 "1917년 12월 6일 아침, 캐나다 노바스코샤의 항구 도시 핼리팩스는 평소처럼 하루를 시작했습니다. 핼리팩스와 건너편 다트머스에는 6만 명이 넘는 사람이 살았고, 제1차 세계대전 때문에 항구는 유럽으로 가는 호송선단이 모이는 곳이었습니다. 상선들은 안쪽 베드퍼드 만에 모여 출항을 기다렸고, 입구에는 잠수함을 막는 그물이 두 겹으로 쳐져 있었습니다. 항구를 지나는 물자의 무게는 전쟁 전의 거의 아홉 배로 늘어 있었습니다. 그 항구로 프랑스 화물선 몽블랑호가 들어오고 있었습니다. 프랑스 정부의 명령으로 뉴욕을 떠나 핼리팩스를 거쳐 프랑스 보르도로 가는 길이었습니다. 이 배가 무엇을 싣고 있었는지 아는 사람은 거의 없었습니다.",
 [(2, "전시 항구"), (6, "뉴욕 → 보르도")],
 ["Halifax Harbour 1917 ships convoy", "Halifax Nova Scotia waterfront 1910s", "Bedford Basin convoy World War I", "SS Mont-Blanc French cargo ship", "Halifax Richmond district 1917 houses", "Halifax Dockyard 1917", "World War I merchant ships harbour Canada", "Halifax Narrows harbour 1917 map", "Dartmouth Halifax ferry 1910s", "Halifax streets 1917 horse carts"],
 "전쟁 중이던 핼리팩스 항구로 정체를 숨긴 프랑스 화물선이 들어왔다.",
 [{"kind": "route", "s": 5, "e": 6, "title": "몽블랑호의 항로", "points": [{"name": "뉴욕", "lat": 40.71, "lon": -74.0}, {"name": "핼리팩스", "lat": 44.65, "lon": -63.57}, {"name": "보르도", "lat": 44.84, "lon": -0.58}], "label": "전쟁터로 가던 길", "pad": 0.15}])

sec("폭탄을 실은 배",
 "몽블랑호의 화물칸에는 폭약의 재료인 피크르산이 2,300톤 들어 있었습니다. 여기에 TNT 500톤과 면화약 10톤이 더해졌습니다. 갑판 위에는 불이 잘 붙는 증기를 내는 벤졸이 드럼통에 담겨 줄지어 실려 있었습니다. 한 척의 배가 도시 하나를 날릴 만한 화약고였던 셈입니다. 벤졸은 불이 붙으면 순식간에 번지고, 피크르산은 열과 충격에 폭발할 수 있는 물질입니다. 그런 화물이 한 배의 화물칸과 갑판에 함께 실려 있었던 것입니다. 이제 이 배가 좁은 항구 수로로 들어서고 있었습니다.",
 [(1, "피크르산 2,300톤"), (4, "떠다니는 화약고")],
 ["picric acid yellow crystals", "TNT explosive crates World War I", "guncotton explosive", "benzol drums on ship deck", "World War I munitions ship loading", "cargo ship hold crates explosives 1917", "steamship deck barrels cargo", "munitions transport convoy World War I", "Halifax Harbour Narrows ships 1917", "SS Mont-Blanc cargo ship"],
 "몽블랑호는 폭약 원료 수천 톤과 벤졸 드럼통을 실은 떠다니는 화약고였다.",
 [{"kind": "bars", "s": 2, "e": 2, "title": "몽블랑호의 화물", "rows": [{"label": "피크르산", "value": 2300, "unit": "톤"}, {"label": "TNT", "value": 500, "unit": "톤"}, {"label": "면화약", "value": 10, "unit": "톤"}]}])

sec("좁은 수로의 충돌",
 "같은 시각 노르웨이 화물선 이모호는 도선사의 안내를 받으며 반대 방향으로 항구를 빠져나가고 있었습니다. 이모호는 석탄이 늦게 도착해 출항이 하루 미뤄졌고, 그 시간을 만회하려고 제한 속도를 넘겨 좁은 수로로 들어섰습니다. 수로 한가운데에서 이모호는 맞은편 쪽으로 밀려 몽블랑호의 앞길을 가로막았습니다. 두 배가 거의 나란해졌을 때 이모호가 경적을 세 번 울리며 엔진을 후진시켰습니다. 그러자 프로펠러의 힘으로 뱃머리가 옆으로 돌아 몽블랑호를 향했습니다. 오전 8시 45분, 이모호의 뱃머리가 몽블랑호 1번 화물칸을 들이받았습니다. 충격은 크지 않았지만 몽블랑호 갑판 위에는 벤졸 드럼이 있었습니다. 충돌 속도는 시속 1.9킬로미터, 약 1노트에 불과했습니다.",
 [(2, "속도 위반"), (4, "경적 세 번")],
 ["SS Imo Norwegian steamship", "Halifax Narrows channel ships collision", "ship collision harbour 1917 painting", "ship bow hitting cargo ship hull", "steamship whistle signals pilot bridge", "Halifax Harbour Narrows Dartmouth shore", "Norwegian steamer relief ship 1917", "ship pilot on bridge 1910s", "Halifax Harbour map Narrows Bedford Basin", "ship propeller reverse engines wake"],
 "속도를 낸 이모호가 수로를 가로막고 1노트로 몽블랑호를 들이받았다.")

sec("불타는 배",
 "충돌로 갑판 위 벤졸 드럼이 부서지면서 증기가 흘러나왔습니다. 이모호의 엔진이 후진하며 튄 불꽃이 증기에 옮겨붙었고, 불은 배 옆면을 타고 번졌습니다. 선장은 곧 폭발할 것이라고 판단해 선원들에게 배를 버리라고 명령했습니다. 선원들은 구명보트를 타고 반대편 해안으로 필사적으로 노를 저었습니다. 주인을 잃은 몽블랑호는 불길을 단 채 떠내려가 6번 부두에 닿았습니다. 부두 주변에서는 많은 사람들이 불타는 배를 구경하려고 창가와 거리로 모여들었습니다. 오전 8시 45분 충돌에서 9시 4분 35초 폭발까지는 겨우 20분이었습니다.",
 [(3, "배를 버려라"), (5, "6번 부두")],
 ["burning ship harbour fire smoke 1917", "lifeboat rowing crew abandon ship", "ship on fire at pier", "Halifax Pier 6 north end 1917", "crowd watching burning ship harbour", "ship fire black smoke dock", "sailors rowing lifeboat toward shore", "Halifax Richmond waterfront railway yards", "windows crowd watching fire street 1910s", "burning steamship drifting harbour"],
 "불붙은 몽블랑호를 선원들이 버리고 떠났고, 배는 6번 부두로 흘러갔다.",
 [{"kind": "timeline", "s": 7, "e": 7, "title": "폭발까지 20분", "events": [{"when": "8시 45분", "text": "이모호와 충돌"}, {"when": "그 뒤", "text": "선원 탈출, 불붙은 채 표류"}, {"when": "9시 4분 35초", "text": "대폭발"}]}])

sec("마지막 전보",
 "배가 불타는 동안 리치먼드 역에는 철도 전신 기사 빈스 코일먼이 있었습니다. 한 선원이 달려와 그 배가 탄약선이라고 알려 주었습니다. 역은 6번 부두 바로 옆이어서 가장 위험한 곳이었습니다. 코일먼은 도망치는 대신 전신기 앞에 남았습니다. 그가 보낸 전문은 이렇습니다. 열차를 세우시오. 탄약선이 불타며 6번 부두로 향하고 있고 곧 폭발할 것입니다. 이 경고를 받은 세인트존발 급행 10호 열차는 로킹엄 역에서 약 15분 멈춰 섰고, 열차에는 300명 가까운 승객이 타고 있었습니다. 코일먼은 45세에 폭발로 숨졌고, 그의 전신 키와 시계는 지금 핼리팩스의 해양 박물관에 전시돼 있습니다. 그의 경고가 얼마나 많은 사람을 살렸는지에 대해서는 역사가들 사이에 논쟁이 있습니다.",
 [(4, "도망치지 않았다"), (6, "열차를 세우시오")],
 ["Vince Coleman telegraph operator Halifax", "Richmond railway station Halifax 1917", "telegraph key Morse code operator", "Intercolonial Railway train 1917", "Rockingham station Nova Scotia", "Maritime Museum of the Atlantic Halifax", "telegraph office 1910s operator at desk", "steam locomotive passenger train 1917 Canada", "Halifax railway yards 1917", "Morse telegraph key close up"],
 "전신 기사 코일먼은 도망치지 않고 열차를 세우라는 마지막 전보를 보냈다.",
 [{"kind": "counter", "s": 8, "e": 8, "title": "급행 10호 열차", "rows": [{"label": "탑승 승객 약", "value": 300, "unit": "명"}, {"label": "로킹엄 역 정차", "value": 15, "unit": "분"}]}])

sec("오전 9시 4분 35초",
 "오전 9시 4분 35초, 몽블랑호가 폭발했습니다. 위력은 TNT 약 2.9킬로톤으로, 핵무기가 등장하기 전까지 인류가 만든 가장 큰 폭발이었습니다. 반경 800미터 안의 건물은 거의 모두 무너졌고 리치먼드 지구는 지도에서 사라졌습니다. 배의 닻대는 3,200미터 밖에 떨어졌고, 포신은 5,600미터 북쪽까지 날아갔습니다. 폭발이 일으킨 바닷물의 파도는 이모호를 해안 위로 밀어 올렸습니다. 파도는 다트머스 터프츠 코브에 대대로 살던 미크맥족 마을도 쓸어 갔습니다. 부두를 구경하던 수많은 사람들 쪽으로 창문 유리가 한꺼번에 깨져 날아들었고, 수백 명이 시력을 잃었습니다.",
 [(2, "핵 이전 최대 폭발"), (3, "리치먼드 소멸")],
 ["Halifax Explosion mushroom smoke cloud 1917", "Halifax Explosion devastation Richmond ruins", "Halifax Explosion aftermath photograph", "Halifax Explosion Imo washed ashore Dartmouth", "Halifax Explosion anchor shank monument", "Halifax Explosion Mont-Blanc gun barrel", "Halifax Explosion blast damage buildings", "Halifax Explosion tsunami harbour", "Halifax Explosion Richmond district destroyed", "broken glass shattered windows ruins 1917"],
 "TNT 2.9킬로톤의 폭발이 반경 800미터를 지웠고 파편은 수 킬로미터를 날았다.",
 [{"kind": "bars", "s": 3, "e": 4, "title": "폭발이 미친 거리", "rows": [{"label": "파괴 반경", "value": 800, "unit": "m"}, {"label": "닻대가 떨어진 곳", "value": 3200, "unit": "m"}, {"label": "포신이 날아간 곳", "value": 5600, "unit": "m"}]}])

sec("눈보라 속의 구조",
 "연기가 걷히자 항구 북쪽은 폐허로 변해 있었습니다. 최소 1,782명이 숨졌고 약 9,000명이 다쳤습니다. 병원은 곧 가득 찼고, 인근 노바스코샤와 뉴브런즈윅에서 구조 열차가 출발했습니다. 그런데 다음 날 눈보라가 몰아쳐 구조를 늦췄고, 무너진 집에 갇힌 생존자들 위로 눈이 쌓였습니다. 미국 보스턴에서도 의료진과 물자를 실은 구호 열차가 눈보라를 뚫고 도착했습니다. 노바스코샤는 그 고마움을 기억해 지금도 해마다 보스턴에 크리스마스 트리를 보냅니다.",
 [(2, "사망 1,782명"), (4, "눈보라")],
 ["Halifax Explosion relief train rescue", "Halifax Explosion blizzard snow ruins", "Halifax Explosion survivors hospital", "Halifax Explosion temporary shelters", "Halifax Explosion rescue workers rubble", "Boston relief train Halifax 1917", "Halifax Explosion injured treated", "Halifax Explosion refugees homeless", "Boston Christmas tree Nova Scotia", "Halifax Explosion cleanup and rebuilding"],
 "1,782명이 숨지고 9,000명이 다쳤으며, 눈보라 속에서도 구호 열차가 달려왔다.",
 [{"kind": "counter", "s": 2, "e": 2, "title": "폭발의 피해", "rows": [{"label": "최소 사망자", "value": 1782, "unit": "명"}, {"label": "부상자 약", "value": 9000, "unit": "명"}]}])

sec("책임은 누구에게",
 "사고 직후 조사에서는 몽블랑호의 선장과 도선사, 해군 장교가 충돌의 책임을 졌습니다. 1918년 4월 법원도 몽블랑호에게 모든 잘못이 있다고 판결했습니다. 그러나 1919년 캐나다 대법원과 1920년 영국 추밀원은 두 배가 똑같이 항해 실수를 했다고 결론 내렸습니다. 형사 재판에서 유죄를 받은 사람은 끝내 나오지 않았습니다. 이모호의 선장 하콘 프롬과 도선사 윌리엄 헤이스는 폭발로 숨졌습니다. 이모호는 나중에 수리돼 고래 기름 운반선이 됐고, 1921년 포클랜드 제도에서 좌초해 버려졌습니다. 시속 1.9킬로미터의 느린 충돌 하나가 항구 도시 하나를 바꿔 놓은 하루였습니다.",
 [(3, "양쪽 모두 책임"), (4, "무죄 판결")],
 ["Halifax Explosion inquiry court 1918", "Halifax Explosion memorial Fort Needham", "Halifax Explosion Richmond rebuilt Hydrostone", "Halifax Explosion survivors memorial service", "SS Imo Guvernoren Falkland Islands wreck", "Halifax Explosion anchor shank Armdale memorial", "Halifax Explosion commemorative bell tower", "court judges 1918 hearing", "Halifax Hydrostone district houses", "Fort Needham memorial Halifax"],
 "법정은 처음엔 몽블랑호를, 마지막엔 두 배 모두를 탓했고 유죄를 받은 사람은 없었다.",
 [{"kind": "timeline", "s": 2, "e": 3, "title": "책임을 가린 재판", "events": [{"when": "1918년 4월", "text": "법원, 몽블랑호 전적 책임"}, {"when": "1919년", "text": "캐나다 대법원, 양쪽 책임"}, {"when": "1920년", "text": "영국 추밀원, 양쪽 같은 책임"}]}])

MOODS = ["mystery", "tension", "tension", "tension_high", "suspense", "climax", "suspense", "relief"]
TERMS = {
 2: [{"sentence": 1, "term": "피크르산", "desc": "강력한 폭약의 원료가 되는 노란 결정. 충격과 열에 민감합니다"}, {"sentence": 3, "term": "벤졸", "desc": "불이 잘 붙는 증기를 내는 투명한 액체 연료"}],
 3: [{"sentence": 1, "term": "도선사", "desc": "항구의 물길을 잘 아는 현지 전문가. 배에 올라 안전하게 안내합니다"}, {"sentence": 8, "term": "노트", "desc": "배의 속도 단위. 1노트는 시속 약 1.85킬로미터"}],
 5: [{"sentence": 1, "term": "전신", "desc": "전기 신호로 글자를 멀리 보내는 통신. 당시 철도 운행의 핵심이었습니다"}],
 6: [{"sentence": 2, "term": "킬로톤", "desc": "폭발의 위력 단위. 1킬로톤은 TNT 1,000톤이 터지는 에너지"}],
 8: [{"sentence": 3, "term": "추밀원", "desc": "당시 영국 제국에서 식민지 재판의 최종 항소를 맡던 기관"}],
}
for i, s_ in enumerate(S, 1):
    s_["mood"] = MOODS[i - 1]
    if i in TERMS:
        s_["terms"] = TERMS[i]

import deep_en
deep_en.apply(S, {
 "titles": ["The harbour before the blast", "A ship loaded with explosives", "Collision in the Narrows", "The burning ship", "The last telegram", "9:04:35 a.m.", "Rescue in a blizzard", "Who was to blame?"],
 "kw": {"전시 항구": "A wartime port", "뉴욕 → 보르도": "New York to Bordeaux", "피크르산 2,300톤": "2,300 t of picric acid", "떠다니는 화약고": "A floating powder keg",
        "속도 위반": "Speeding", "경적 세 번": "Three whistle blasts", "배를 버려라": "Abandon ship", "6번 부두": "Pier 6", "도망치지 않았다": "He did not flee",
        "열차를 세우시오": "Hold the train", "핵 이전 최대 폭발": "Largest blast before nuclear weapons", "리치먼드 소멸": "Richmond wiped out", "사망 1,782명": "At least 1,782 dead",
        "눈보라": "Blizzard", "양쪽 모두 책임": "Both ships at fault", "무죄 판결": "No one convicted"},
 "terms": {"피크르산": ("Picric acid", "A yellow crystal used to make powerful explosives; sensitive to shock and heat"), "벤졸": ("Benzol", "A clear liquid fuel whose vapor ignites easily"),
           "도선사": ("Harbour pilot", "A local expert who guides ships through a port"), "노트": ("Knot", "Speed unit; 1 knot is about 1.85 km/h"),
           "전신": ("Telegraph", "Sends text by electric signals; key to railway operations then"), "킬로톤": ("Kiloton", "Unit of blast power; 1 kt equals 1,000 t of TNT"),
           "추밀원": ("Privy Council", "The final court of appeal for the British Empire at the time")}})
data = {
 "manual": True, "style": "story", "n": len(S), "minutes": 8.0, "created": time.strftime("%Y-%m-%d %H:%M"), "instruction": "수작업 대본(핼리팩스 폭발 1917)", "sections": S,
 "intro_text": "1917년 12월 6일 아침, 시속 2킬로미터도 안 되는 느린 충돌이 항구 도시 하나를 지웠습니다. 폭약을 가득 실은 배는 왜 그 수로에 있었고, 불타는 배를 두고 사람들은 무엇을 했을까요? 이 영상은 충돌의 순간, 마지막 전보를 보낸 기사, 핵 이전 최대 폭발, 그리고 책임을 가린 재판까지 순서대로 따라갑니다.",
 "outro_text": "배 두 척의 서툰 항해, 불타는 배를 구경하던 사람들, 그리고 끝까지 전신기 앞에 남은 한 사람. 1,782명이 숨진 핼리팩스 폭발은 작은 실수가 얼마나 크게 번질 수 있는지 보여 줍니다. 다음에도 놓치지 않을 만한 사건 이야기로 돌아오겠습니다.",
 "thumb": {"banner": "도시를 지운 20분", "big": "배 두 척의 충돌", "count": "1,782명 사망, 핵 이전 최대 폭발"},
}
ok = True
for i, s in enumerate(S, 1):
    for a in s.get("anim") or []:
        v = A.verify(a, s["narration"])
        print(i, a["kind"], v)
        ok &= v
tot = 0
for i, s in enumerate(S, 1):
    n = len(re.sub(r"\s", "", s["narration"]))
    tot += n
    ns = len([x for x in re.split(r"(?<=[.!?])\s+", s["narration"].strip()) if x])
    print(i, s["title"], n, "자", ns, "문장", [(a["s"], a["e"]) for a in s.get("anim") or []], [t["sentence"] for t in s.get("terms") or []])
    for a in s.get("anim") or []:
        if a["e"] > ns:
            print("  !! anim e 범위 초과")
    for t in s.get("terms") or []:
        if t["sentence"] > ns:
            print("  !! term sentence 범위 초과")
print("총", tot, "자")
if "--write" in sys.argv and ok:
    db = json.load(open("facts_db.json", encoding="utf-8"))
    src = next((k for k, it in enumerate(db) if it.get("wiki_title") == "Halifax_Explosion" and it.get("status") == "deep_src"), None)
    if src is None:
        db.append({"country": "캐나다", "topic": "핼리팩스 폭발 (1917)", "theme": "문화", "hook": "", "body": "", "twist": "", "wiki_title": "Halifax_Explosion",
                   "source_url": "https://en.wikipedia.org/wiki/Halifax_Explosion", "status": "deep_src", "narration": "", "image_queries": [], "scene_count": 0})
        src = len(db) - 1
        json.dump(db, open("facts_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    db[src]["narration"] = " ".join(x["narration"] for x in S)      # 심층편 소재는 대본이 비어 있으면 시작하지 않는다
    db[src]["hook"] = S[0]["narration"].split(". ")[0] + "."
    json.dump(db, open("facts_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    d = json.load(open("deep_db.json", encoding="utf-8"))
    d[str(src)] = data
    json.dump(d, open("deep_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("saved src =", src)
