# -*- coding: utf-8 -*-
"""화성 기후 궤도선(1999) 단위 심화편 수작업 대본 -> deep_db.json['1047'].  이미지는 deep_img/1047 의 기존 장면(검색어 그대로)을 재사용.
사실 근거: NASA MCO Mishap Investigation Board Phase I report(1999-11-10), NASA press release 99-134, NASA SMA 'Lost in Translation', Wikipedia"""
import json, sys, time, re
sys.path.insert(0, ".")
import anim_info as A

OLD = json.load(open("deep_db.json", encoding="utf-8"))["1047"]["sections"]
S = []
def sec(title, narr, kws, recap, anim=None):
    k = len(S)
    S.append({"title": title, "narration": narr, "keywords": [{"sentence": a, "text": b} for a, b in kws], "kw_manual": True,
              "recap": recap, "image_queries": list(OLD[k]["image_queries"]), "angle": "직접 입력", "locked": True, **({"anim": anim} if anim else {})})

sec("49초 일찍 끊긴 신호",
 "1999년 9월 23일 새벽 2시, 미국 캘리포니아의 제트추진연구소 관제실에는 아홉 달 반을 기다려 온 순간이 다가오고 있었습니다. "
 "화성 기후 궤도선이 엔진에 불을 붙여 화성 궤도로 들어가는 날이었습니다. "
 "탐사선은 화성 뒤편으로 돌아 들어가며 잠시 교신이 끊기게 되어 있었고, 관제사들은 그 뒤에 신호가 다시 잡히기를 기다렸습니다. "
 "그런데 신호는 예정보다 49초 일찍 끊겼고, 끝내 돌아오지 않았습니다. "
 "화면에는 아무 데이터도 들어오지 않았고 관제실은 조용해졌습니다. "
 "원인은 엔진 고장도, 우주 먼지도 아니었습니다. "
 "지구에서 쓰던 계산 프로그램 하나가 숫자를 엉뚱한 단위로 내놓았다는 것, 그것이 전부였습니다.",
 [(4, "49초 일찍"), (7, "단위 하나의 실수")], "아홉 달 반을 날아온 탐사선이 궤도에 들기 직전 신호가 끊겼다.")

sec("화성의 날씨를 보러 가다",
 "화성 기후 궤도선은 이름 그대로 화성의 날씨를 지켜보려고 만든 탐사선이었습니다. "
 "무게는 638킬로그램으로 승용차 한 대보다 가벼웠고, 1998년 12월 11일 델타 II 로켓에 실려 지구를 떠났습니다. "
 "맡은 일은 두 가지였습니다. "
 "하나는 화성의 대기와 먼지, 얼음의 변화를 날마다 기록하는 것이었고, 다른 하나는 뒤따라 도착할 화성 극지 착륙선과 지구 사이의 통신을 이어 주는 것이었습니다. "
 "그래서 이 탐사선이 무사히 궤도에 오르는 일은 자기 임무뿐 아니라 착륙선의 운명과도 이어져 있었습니다. "
 "지구에서 화성까지는 약 아홉 달 반이 걸렸습니다. "
 "그 긴 항해 동안 탐사선은 자세를 바로잡으려고 작은 추진기를 여러 번 짧게 쏘았고, 그 기록은 지구의 컴퓨터로 전해져 항로 계산에 쓰였습니다. "
 "바로 이 기록 속에 아무도 보지 못한 문제가 숨어 있었습니다.",
 [(2, "638킬로그램"), (4, "날씨 기록 + 통신 중계"), (8, "기록 속의 함정")], "화성의 날씨를 기록하고 착륙선 통신을 이어 줄 작은 탐사선이었다.",
 [{"kind": "timeline", "s": 2, "e": 6, "title": "발사에서 도착까지", "events": [{"when": "1998년 12월 11일", "text": "델타 II 로켓으로 발사"}, {"when": "약 아홉 달 반", "text": "화성까지의 항해"}]}])

sec("엉뚱한 단위로 적힌 숫자",
 "탐사선은 자세를 유지하는 동안 회전하려는 힘이 조금씩 쌓였고, 그때마다 작은 추진기를 쏘아 그 힘을 덜어 냈습니다. "
 "이 작업이 있을 때마다 추진기가 낸 힘의 크기가 파일로 정리되어 지구로 내려왔습니다. "
 "그 파일을 만드는 프로그램은 탐사선을 제작한 록히드 마틴 쪽에서 짠 것이었습니다. "
 "이 프로그램은 힘의 크기를 파운드힘초라는 단위로 내놓았습니다. "
 "미국에서 오래 써 온 야드파운드법의 단위입니다. "
 "반면 NASA 항법팀의 계산 프로그램은 약속대로 이 값을 뉴턴초, 곧 미터법 단위로 읽었습니다. "
 "두 단위 사이에는 약 4.45배의 차이가 있습니다. "
 "숫자는 그대로인데 단위만 달랐으니, 항법팀은 추진기의 힘을 실제보다 훨씬 작게 받아들인 셈이었습니다. "
 "두 팀이 따르기로 한 설계 문서에는 분명히 미터법으로 적혀 있었지만, 그 약속은 지켜지지 않았습니다.",
 [(4, "파운드힘초"), (6, "뉴턴초"), (7, "4.45배 차이")], "야드파운드법으로 나온 값을 미터법으로 읽어, 힘이 4.45배 작게 계산됐다.",
 [{"kind": "counter", "s": 7, "e": 8, "title": "두 단위의 차이", "rows": [{"label": "단위 환산 배율", "value": 4.45, "unit": "배"}]}])

sec("눈덩이처럼 불어난 오차",
 "문제는 이 오차가 한 번으로 끝나지 않았다는 점입니다. "
 "추진기를 쏠 때마다 실제보다 작게 계산된 힘이 항로 계산에 더해졌고, 아홉 달이 지나는 동안 그 차이는 눈덩이처럼 불어났습니다. "
 "지구에서 보는 탐사선은 계산상의 위치에서 점점 벗어나 있었지만, 계산하는 쪽은 그 사실을 알지 못했습니다. "
 "화성 근처에서 탐사선이 지나갈 가장 낮은 높이는 지표 위 226킬로미터로 계획되어 있었습니다. "
 "그러나 실제 항로는 그보다 훨씬 낮은 쪽으로 기울고 있었습니다. "
 "엔진 점화를 한 시간쯤 앞두고 나온 추적 자료는 약 110킬로미터를 가리켰습니다. "
 "탐사선이 대기에 부서지지 않고 버틸 수 있는 한계는 80킬로미터 안팎이었으니, 그 시점에는 아직 살아 있는 높이였습니다. "
 "그러나 나중에 이루어진 분석에서 실제 높이는 약 57킬로미터까지 내려가 있었던 것으로 추정되었습니다.",
 [(2, "아홉 달의 누적"), (4, "계획 226km"), (8, "실제 약 57km")], "작은 오차가 아홉 달 동안 쌓여 계획보다 170킬로미터 가까이 낮은 항로가 됐다.",
 [{"kind": "bars", "s": 4, "e": 8, "title": "화성 근접 높이", "rows": [{"label": "계획", "value": 226, "unit": "km"}, {"label": "점화 직전 추적", "value": 110, "unit": "km"}, {"label": "버틸 수 있는 한계", "value": 80, "unit": "km"}, {"label": "실제 추정", "value": 57, "unit": "km"}]}])

sec("들리지 않은 걱정",
 "사실 항법팀 일부는 항해 중에도 무언가 이상하다는 느낌을 받고 있었습니다. "
 "예측한 위치와 실제 추적 결과가 자꾸 어긋났기 때문입니다. "
 "하지만 그 걱정은 공식 문제로 올라가지 못하고 비공식적인 대화 속에서 흘러가 버렸습니다. "
 "마지막으로 항로를 한 번 더 고치는 방안도 논의되었지만 실행되지는 않았습니다. "
 "당시 자료로는 항로가 아직 안전한 범위에 있다고 보였기 때문입니다. "
 "게다가 같은 운영팀이 세 탐사선을 한꺼번에 맡고 있어 일손도 빠듯했습니다. "
 "그리고 9월 23일, 엔진이 점화되었습니다. "
 "탐사선은 계획보다 훨씬 낮은 높이로 화성에 다가갔고, 예정보다 일찍 신호가 끊긴 것은 화성 뒤편으로 숨어서가 아니라 대기 속으로 너무 깊이 들어갔기 때문이었을 것으로 봅니다. "
 "탐사선은 대기에서 부서졌거나, 대기를 스치고 우주로 튕겨 나갔을 것으로 추정됩니다.",
 [(3, "공식 보고가 안 됨"), (6, "세 탐사선을 한 팀이"), (8, "너무 낮은 진입")], "이상을 느낀 사람은 있었지만 걱정은 공식 경로에 닿지 못했다.",
 None)

sec("조사위원회의 결론",
 "NASA는 곧바로 조사위원회를 꾸렸고, 1999년 11월 10일 첫 보고서가 나왔습니다. "
 "직접적인 원인은 분명했습니다. "
 "지상 항법 소프트웨어가 야드파운드법 단위를 미터법으로 바꾸지 못했다는 것이었습니다. "
 "하지만 위원회가 더 깊이 들여다본 것은 왜 그 실수가 어느 관문에서도 걸러지지 않았느냐였습니다. "
 "설계 문서에 적힌 단위 규칙을 프로그램을 만들고 시험하는 과정에서 제대로 확인하지 않았고, 처음부터 끝까지 이어서 점검하는 시험도 부족했습니다. "
 "항법팀은 인원이 적었고 교육도 충분하지 않았으며, 팀 사이에서 위험 신호를 나누는 통로도 약했습니다. "
 "한 사람의 실수가 아니라 여러 겹의 안전장치가 하나씩 비어 있었던 셈입니다.",
 [(3, "단위 변환 실패"), (4, "왜 못 걸렀나"), (7, "비어 있던 안전장치")], "단위 실수가 직접 원인이었지만, 걸러 내지 못한 구조가 더 큰 문제였다.")

sec("빠르고 싸게의 대가",
 "이 사고는 당시 NASA의 분위기와도 떼어 놓고 보기 어렵습니다. "
 "1990년대의 NASA는 더 빠르게, 더 좋게, 더 싸게라는 구호 아래 작고 값싼 탐사선을 자주 보내는 방식을 밀고 있었습니다. "
 "비용과 일정이 빠듯해지면 가장 먼저 줄어드는 것이 확인하고 되묻는 시간입니다. "
 "조사위원회는 두 번째 보고서에서 프로젝트 관리 전반을 따로 다루었습니다. "
 "더 뼈아픈 일은 같은 해 12월에 일어났습니다. "
 "같은 계획의 짝이던 화성 극지 착륙선이 착륙 도중 교신이 끊긴 것입니다. "
 "이쪽은 단위 문제가 아니라 하강 소프트웨어의 다른 결함이 원인으로 꼽혔습니다. "
 "원인은 달랐어도 연이은 두 번의 실패 뒤에 NASA는 탐사 계획의 관리 방식을 크게 되짚어야 했습니다.",
 [(2, "더 빠르게, 더 싸게"), (3, "줄어드는 확인 시간"), (6, "착륙선도 실패")], "빠듯한 일정과 비용 속에서 확인 시간이 줄었고, 같은 해 착륙선도 실패했다.")

sec("작은 약속이 남긴 것",
 "NASA는 이 사고를 번역 과정에서 길을 잃은 단위라는 안전 교훈으로 정리해 지금도 공개하고 있습니다. "
 "교훈의 핵심은 계산을 더 잘하라는 말이 아니었습니다. "
 "숫자는 맞았습니다. "
 "틀린 것은 그 숫자가 무엇을 뜻하는지에 대한 약속이 두 팀 사이에서 어긋난 것이었습니다. "
 "그리고 그 어긋남을 의심한 사람이 있었는데도 목소리가 공식 경로에 닿지 못했습니다. "
 "화성 기후 궤도선은 화성의 날씨를 한 장도 기록하지 못했습니다. "
 "대신 확인하지 않은 가정 하나가 얼마나 멀리 갈 수 있는지를 보여 주는 가장 유명한 사례로, 지금도 공학 교육과 안전 교육에 남아 있습니다.",
 [(1, "교훈으로 남다"), (4, "숫자가 아닌 약속의 문제"), (7, "가장 유명한 사례")], "숫자는 맞았지만 단위에 대한 약속이 어긋났고, 그 교훈이 지금도 남아 있다.")

MOODS = ["mystery", "mystery", "tension", "tension_high", "suspense", "relief", "suspense", "relief"]
TERMS = {
 1: [{"sentence": 1, "term": "제트추진연구소", "desc": "NASA의 무인 탐사선을 설계하고 관제하는 연구소. 흔히 JPL이라고 부릅니다"}],
 3: [{"sentence": 4, "term": "파운드힘초", "desc": "힘을 시간에 곱한 충격량의 야드파운드법 단위"}, {"sentence": 6, "term": "뉴턴초", "desc": "같은 충격량을 나타내는 미터법 단위. 1파운드힘초는 약 4.45뉴턴초"}],
 4: [{"sentence": 4, "term": "근접 높이", "desc": "탐사선이 화성에 가장 가까이 지나가는 지점의 지표 위 높이"}],
}
for i, s_ in enumerate(S, 1):
    s_["mood"] = MOODS[i - 1]
    if i in TERMS:
        s_["terms"] = TERMS[i]

import deep_en
deep_en.apply(S, {
 "titles": ["Signal lost 49 seconds early", "Sent to watch Mars's weather", "Numbers in the wrong units", "An error that snowballed", "The worry nobody heard", "What the board concluded", "The price of faster and cheaper", "What a small agreement left behind"],
 "kw": {"49초 일찍": "49 seconds early", "단위 하나의 실수": "One unit mistake", "638킬로그램": "638 kg", "날씨 기록 + 통신 중계": "Weather data + comms relay", "기록 속의 함정": "A trap in the logs",
        "파운드힘초": "Pound-force seconds", "뉴턴초": "Newton-seconds", "4.45배 차이": "A factor of 4.45", "아홉 달의 누적": "Nine months of drift", "계획 226km": "Planned: 226 km", "실제 약 57km": "Actual: about 57 km",
        "공식 보고가 안 됨": "Never formally raised", "세 탐사선을 한 팀이": "One team, three missions", "너무 낮은 진입": "Entry far too low", "단위 변환 실패": "Failed unit conversion",
        "왜 못 걸렀나": "Why was it missed?", "비어 있던 안전장치": "Missing safeguards", "더 빠르게, 더 싸게": "Faster, better, cheaper", "줄어드는 확인 시간": "Less time to double-check", "착륙선도 실패": "The lander failed too",
        "교훈으로 남다": "Kept as a lesson", "숫자가 아닌 약속의 문제": "A broken agreement, not bad math", "가장 유명한 사례": "The classic case"},
 "terms": {"제트추진연구소": ("Jet Propulsion Laboratory", "NASA's lab that designs and operates robotic spacecraft (JPL)"), "파운드힘초": ("Pound-force second", "US customary unit of impulse"),
           "뉴턴초": ("Newton-second", "Metric unit of impulse; 1 lbf·s is about 4.45 N·s"), "근접 높이": ("Periapsis altitude", "Height above the surface at the closest point of the pass")}})
data = {
 "manual": True, "style": "story", "n": len(S), "minutes": 7.0, "created": time.strftime("%Y-%m-%d %H:%M"), "instruction": "수작업 대본(화성 기후 궤도선 단위 심화편)", "sections": S,
 "video_title": "화성 기후 궤도선 | 숫자는 맞았는데 단위가 달랐다",
 "intro_style": "slow", "intro_badge": "심화편",
 "intro_text": "1999년 9월, 화성 앞까지 아홉 달 반을 날아온 탐사선이 엔진에 불을 붙인 지 몇 분 만에 사라졌습니다. 고장도, 충돌도 아니었습니다. 원인은 계산 프로그램이 내놓은 숫자 옆의 단위 하나였습니다. 어떻게 그런 일이 가능했는지, 처음부터 차근차근 따라가 보겠습니다.",
 "outro_text": "화성 기후 궤도선이 남긴 것은 화성의 날씨 사진이 아니라 확인에 관한 교훈이었습니다. 숫자 옆에 붙은 단위를 끝까지 맞춰 본 사람이 한 명만 더 있었다면, 아홉 달의 항해는 다른 결말을 맞았을지 모릅니다. 가장 큰 사고는 가장 작은 가정에서 시작되었습니다.",
 "thumb": {"banner": "숫자는 맞았다", "big": "단위가 달랐다", "count": "1999 화성 탐사선 실종", "mode": "image", "image": "deep_img/1047/1/scene_01.jpg", "title": "숫자는 맞았는데 단위가 달랐다"},
}
ok = True
for i, s in enumerate(S, 1):
    for a in s.get("anim") or []:
        v = A.verify(a, s["narration"]); print(i, a["kind"], v); ok &= bool(v)
tot = 0
for i, s in enumerate(S, 1):
    n = len(re.sub(r"\s", "", s["narration"])); tot += n
    ns = len([x for x in re.split(r"(?<=[.!?])\s+", s["narration"].strip()) if x])
    print(i, s["title"], n, "자", ns, "문장")
    for a in s.get("anim") or []:
        if a["e"] > ns: print("  !! anim 범위"); ok = False
    for t in s.get("terms") or []:
        if t["sentence"] > ns: print("  !! term 범위"); ok = False
    for k in s["keywords"]:
        if k["sentence"] > ns: print("  !! kw 범위"); ok = False
print("총", tot, "자")
if "--write" in sys.argv and ok:
    d = json.load(open("deep_db.json", encoding="utf-8"))
    old = d["1047"]; data["created"] = old.get("created", data["created"])
    d["1047"] = data
    json.dump(d, open("deep_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("saved 1047")
