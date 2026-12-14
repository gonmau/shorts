# -*- coding: utf-8 -*-
"""김리 글라이더 롱폼(심층편) 수작업 대본 -> deep_db.json['1037'] 에 저장. (사실은 위키백과 Gimli Glider, thisdayinaviation, CBC 아카이브 기준)"""
import json, sys, time
sys.path.insert(0, ".")
import anim_info as A

S = []
def sec(title, narr, kws, qs, recap, anim=None):
    S.append({"title": title, "narration": narr, "keywords": [{"sentence": a, "text": b} for a, b in kws], "kw_manual": True,
              "recap": recap, "image_queries": qs, "angle": "직접 입력", "locked": True, **({"anim": anim} if anim else {})})

sec("엔진이 멈춘 신형 여객기",
 "1983년 7월 23일, 캐나다 상공 41,000피트에서 여객기의 엔진 두 개가 모두 멈췄습니다. 에어 캐나다 143편, 보잉 767이었고 승객 61명과 승무원 8명이 타고 있었습니다. 이 기체는 767 중 47번째로 만들어져 인도된 지 넉 달도 되지 않은 새 비행기였습니다. 노선은 몬트리올에서 오타와를 거쳐 에드먼턴으로 가는 정기편이었습니다. 고장 난 엔진은 없었습니다. 연료가 모자랐을 뿐입니다. 조종사들은 연료가 충분하다고 믿고 이륙했습니다. 그 믿음은 단위 하나를 잘못 읽은 계산에서 시작됐습니다.",
 [(1, "엔진 두 개 정지"), (3, "47번째 767")],
 ["Air Canada Boeing 767 C-GAUN Gimli Glider", "Boeing 767-200 Air Canada 1980s", "Boeing 767 on runway takeoff", "Montreal Dorval airport 1980s", "airliner cruising at high altitude above clouds", "Boeing 767 cockpit glass cockpit", "Air Canada passengers boarding airliner 1980s", "Boeing 767 first flight 1981", "Canada map flight route Montreal Edmonton", "jet airliner engine closeup"],
 "새 767이 단위 하나를 잘못 읽은 연료 계산 때문에 하늘에서 멈췄다.",
 [{"kind": "counter", "s": 1, "e": 1, "title": "엔진이 멈춘 고도", "rows": [{"label": "캐나다 상공", "value": 41000, "unit": "피트"}]}])

sec("고장 난 연료계",
 "사건의 씨앗은 하루 전 에드먼턴에서 뿌려졌습니다. 이 767의 연료량 지시 장치에서 결함이 발견됐고, 정비사는 회로 차단기를 뽑아 고장 난 채널을 꺼 두었습니다. 그날의 기장들은 계기를 믿는 대신 연료 탱크에 막대를 넣어 재는 방식으로 연료를 확인했습니다. 7월 23일 몬트리올에서 조종을 넘겨받은 사람은 밥 피어슨 기장과 모리스 퀸탈 부기장이었습니다. 한 정비사가 꺼 둔 채널을 다시 켰지만 자체 점검이 실패했고, 그는 그대로 켜 둔 채 자리를 떠났습니다. 그 결과 연료 계기판은 완전히 비어 버렸습니다. 피어슨은 오타와에 들르지 않고 에드먼턴까지 한 번에 갈 연료를 싣기로 했습니다. 이제 연료가 얼마나 들었는지는 막대로 잰 눈금과 계산에만 달려 있었습니다.",
 [(2, "연료계 결함"), (6, "계기판 먹통")],
 ["Boeing 767 cockpit fuel gauges instruments", "aircraft maintenance technician circuit breaker panel", "airline mechanic inspecting jet at night", "fuel quantity indicator aircraft panel", "dipstick measuring fuel tank aircraft wing", "Edmonton International Airport 1980s", "airline captain and first officer in cockpit 1980s", "aircraft refueling truck airport", "blank cockpit display screen", "Montreal Mirabel Dorval airport terminal 1983"],
 "고장 난 연료계 탓에 연료는 막대로 재서 직접 계산해야 했다.")

sec("킬로그램과 파운드의 함정",
 "비행 계획서가 요구한 연료는 22,300킬로그램이었습니다. 막대로 재 보니 탱크에는 7,682리터가 남아 있었습니다. 리터를 킬로그램으로 바꾸려면 연료 밀도를 곱해야 합니다. 올바른 밀도는 리터당 0.803킬로그램인데, 급유 서류에는 리터당 1.77파운드라고 적혀 있었습니다. 정비 팀은 이 1.77을 파운드가 아니라 킬로그램으로 읽고 계산했습니다. 그래서 약 20,088리터를 더 실어야 하는데 4,917리터만 실었습니다. 이렇게 실린 연료는 약 10,100킬로그램으로, 필요한 양의 절반에도 못 미쳤습니다. 이 767은 캐나다에서 처음으로 날게 된 미터법 비행기였고, 지상 직원들은 오랫동안 파운드로 일해 왔습니다. 게다가 비행기관사가 없는 2인 승무로 바뀌면서, 연료 계산의 책임이 누구에게 있는지도 정해져 있지 않았습니다.",
 [(4, "0.803 대 1.77"), (7, "필요량의 절반")],
 ["fuel density conversion kilograms pounds", "calculator and flight plan paperwork", "aircraft fuel truck refueling jet airliner", "metric conversion Canada 1970s signs kilometres", "fuel tank gauge dipstick measuring", "airline dispatch office flight planning 1980s", "Boeing 767 refueling at gate", "pounds and kilograms weighing scale", "mathematics calculation mistake chalkboard", "Air Canada ground crew airport ramp"],
 "리터당 1.77파운드를 킬로그램으로 읽는 바람에 연료가 절반도 안 실렸다.",
 [{"kind": "bars", "s": 6, "e": 7, "title": "연료량 비교", "rows": [{"label": "필요한 연료", "value": 22300, "unit": "kg"}, {"label": "실제로 실린 연료", "value": 10100, "unit": "kg"}]}])

sec("오타와에서도 반복된 계산",
 "비행기는 몬트리올을 이륙해 오타와에 착륙했습니다. 오타와에서 막대로 잰 연료는 11,430리터였고, 급유원이 알려 준 밀도는 1.78이었습니다. 똑같은 계산이 한 번 더 되풀이됐습니다. 피어슨은 비행 컴퓨터에 20,400킬로그램이 실려 있다고 입력했지만, 실제 연료는 9,250킬로그램이었습니다. 두 배가 넘는 차이였는데 아무도 알아채지 못했습니다. 추가 급유는 하지 않았습니다. 승객 61명을 태운 767은 에드먼턴을 향해 다시 이륙했습니다.",
 [(2, "11,430리터"), (4, "입력 20,400kg")],
 ["Ottawa airport 1980s terminal", "Boeing 767 landing at airport", "Boeing 767 taking off runway", "flight management computer cockpit", "airport tarmac sunset airliner", "pilot entering data into flight computer", "fuel truck beside airliner wing", "Boeing 767 climbing departure clouds", "Canada prairies from the air", "airliner passengers window seat sky"],
 "오타와에서도 같은 계산이 되풀이돼 실제 연료는 컴퓨터 입력의 절반이었다.",
 [{"kind": "bars", "s": 4, "e": 5, "title": "컴퓨터 입력과 실제 연료", "rows": [{"label": "컴퓨터에 입력한 연료", "value": 20400, "unit": "kg"}, {"label": "실제 연료", "value": 9250, "unit": "kg"}]}])

sec("41,000피트의 경보음",
 "비행기가 온타리오주 레드 레이크 상공 41,000피트를 지날 때였습니다. 왼쪽 엔진의 연료 압력 경보가 울렸고, 곧이어 오른쪽 엔진 경보도 울렸습니다. 조종사들은 윈니펙으로 항로를 돌렸습니다. 몇 초 뒤 왼쪽 엔진이 꺼졌고, 승무원 누구도 들어 본 적 없는 모든 엔진 정지 경보가 울렸습니다. 오른쪽 엔진도 곧 멈췄습니다. 전자식 비행 계기가 꺼지고 배터리로 움직이는 예비 계기만 남았는데, 그중에는 승강계가 없었습니다. 엔진이 만들던 전기와 유압이 사라지자 램 에어 터빈이라는 작은 바람개비가 내려와 최소한의 유압만 지탱했습니다. 이런 상황에서 따라 할 절차서는 존재하지 않았습니다.",
 [(2, "연료 압력 경보"), (4, "모든 엔진 정지")],
 ["airliner cockpit warning lights alarm", "Boeing 767 cockpit pilots emergency", "Red Lake Ontario aerial view", "Boeing 767 ram air turbine RAT", "airliner at high altitude sunset clouds", "cockpit instrument panel battery backup altimeter", "engine failure jet engine turbine", "Winnipeg airport aerial 1980s", "airliner descending through clouds", "pilots hands on control yoke cockpit"],
 "41,000피트에서 엔진 두 개가 멈췄고 이런 상황의 절차서는 없었다.")

sec("글라이더 조종사의 계산",
 "피어슨 기장은 엔진이 없는 비행기, 글라이더를 직접 타던 조종사였습니다. 그는 767이 이제 거대한 글라이더가 되었다고 판단했습니다. 속도는 220노트, 시속 약 410킬로미터로 맞췄습니다. 767의 활공비는 약 12대 1로, 이상적인 값인 약 20대 1에는 못 미쳤습니다. 퀸탈 부기장은 예비 고도계와 윈니펙 관제 레이더가 알려 주는 거리로 도착 가능성을 계산했습니다. 결과는 윈니펙까지 닿지 못한다는 것이었습니다. 그때 퀸탈이 복무 시절 근무했던 김리 공군 기지를 떠올렸습니다. 이미 폐쇄된 옛 캐나다 공군 기지의 활주로가 가까이 있었던 것입니다. 레드 레이크에서 김리까지는 약 225킬로미터였습니다. 피어슨은 기수를 김리로 돌렸습니다.",
 [(1, "글라이더 조종사"), (6, "윈니펙 불가")],
 ["glider sailplane pilot soaring", "Blanik L-13 sailplane", "Gimli Manitoba former RCAF station runway aerial", "Winnipeg aerial view Manitoba", "airliner gliding without engines sky", "pilot calculating distance altitude gauge", "Manitoba prairie landscape Lake Winnipeg", "Royal Canadian Air Force base 1960s", "map of Manitoba Red Lake Gimli", "Lake Winnipeg shoreline Gimli"],
 "글라이더 경험의 피어슨과 옛 기지를 아는 퀸탈이 김리를 택했다.",
 [{"kind": "route", "s": 9, "e": 10, "title": "레드 레이크에서 김리까지", "points": [{"name": "레드 레이크", "lat": 51.02, "lon": -93.83}, {"name": "김리", "lat": 50.63, "lon": -96.99}], "label": "약 225킬로미터", "pad": 0.3}])

sec("경주 트랙 위의 착륙",
 "그런데 김리 활주로의 일부는 이미 자동차 경주 트랙으로 바뀌어 있었습니다. 그날은 윈니펙 스포츠카 클럽의 가족의 날이어서 활주로와 주변에 차와 캠핑객이 가득했습니다. 비행기는 너무 높고 빠르게 접근하고 있었습니다. 피어슨은 일부러 방향타와 조종간을 엇갈리게 밟아 비행기를 옆으로 미끄러뜨리는 포워드 슬립으로 고도를 깎았습니다. 바퀴는 중력으로 내려왔지만 앞바퀴는 완전히 잠기지 않았습니다. 착지하자마자 피어슨이 힘껏 브레이크를 밟아 타이어 두 개가 터졌고, 접힌 앞바퀴가 땅을 긁으며 불꽃이 튀었습니다. 자전거를 타던 소년 두 명이 가까스로 비켜났습니다. 비행기는 가드레일 근처에서 멈췄고, 코 부분의 작은 불은 경주 참가자들이 소화기로 껐습니다. 연료가 떨어진 지 17분 만이었습니다. 승객 61명을 포함한 69명이 전원 살아남았고, 10명이 다쳤는데 일부는 짧은 탈출 슬라이드 때문이었습니다.",
 [(4, "포워드 슬립"), (9, "17분 만에 착륙")],
 ["Gimli Industrial Park airport runway race track", "Gimli Glider landing site Manitoba", "Boeing 767 nose gear collapsed on runway", "sports car race at airfield 1980s spectators", "forward slip landing aircraft sideslip", "airliner emergency evacuation slides", "firefighters extinguisher aircraft nose", "children riding bicycles runway", "Boeing 767 skidding on runway sparks", "passengers evacuating via inflatable slide"],
 "너무 높고 빠른 767이 포워드 슬립으로 경주장에 내려 69명이 전원 살았다.",
 [{"kind": "counter", "s": 9, "e": 10, "title": "연료가 떨어진 뒤 착륙까지", "rows": [{"label": "활공 시간", "value": 17, "unit": "분"}, {"label": "생존자", "value": 69, "unit": "명 전원"}]}])

sec("영웅과 징계, 그 뒤의 비행기",
 "조사 위원회는 에어 캐나다의 조직과 장비 결함을 사고의 원인으로 지목했습니다. 동시에 승무원들의 전문성과 기량은 높이 평가했습니다. 그러나 1983년 10월 에어 캐나다는 피어슨을 6개월 강등하고 퀸탈을 2주 정직시켰으며, 정비 직원 3명도 정직했습니다. 두 사람은 나중에 항소해 다시 비행에 복귀했습니다. 1985년 두 사람은 국제항공연맹이 주는 첫 뛰어난 조종 기량 디플로마를 받았습니다. 밴쿠버 시뮬레이터에서 같은 상황을 시험한 다른 승무원들은 모두 추락했습니다. 비행기는 임시 수리와 정식 수리를 마치고 약 25년을 더 날았습니다. 2008년 1월 1일 마지막 상업 비행을 했고, 같은 달 24일 피어슨과 퀸탈이 탄 채 캘리포니아 모하비 사막의 보관소로 마지막 비행을 했습니다. 단위 하나를 잘못 읽은 계산이 69명의 목숨을 걸었고, 두 조종사의 판단이 그것을 지켜 냈습니다.",
 [(3, "강등과 정직"), (5, "국제항공연맹 디플로마")],
 ["Air Canada Boeing 767 C-GAUN retired Mojave", "aircraft boneyard Mojave California", "Gimli Glider museum exhibit Manitoba", "aviation safety investigation report documents", "pilot receiving award diploma ceremony", "flight simulator cockpit training", "Air Canada Boeing 767 in flight 2000s", "Gimli Glider mural Manitoba", "Mojave airport aircraft storage desert", "airline pilots uniform portrait 1980s"],
 "두 조종사는 징계를 받았지만 항소로 복귀했고 비행기는 25년 더 날았다.",
 [{"kind": "timeline", "s": 3, "e": 5, "title": "사고 이후", "events": [{"when": "1983년 10월", "text": "기장 강등, 부기장 정직"}, {"when": "1985년", "text": "국제항공연맹 첫 디플로마"}]}])

MOODS = ["mystery", "tension", "tension", "tension_high", "climax", "suspense", "peak", "relief"]
TERMS = {
 2: [{"sentence": 2, "term": "연료량 지시 장치", "desc": "탱크에 연료가 얼마나 남았는지 계기판에 보여 주는 장치"}, {"sentence": 2, "term": "회로 차단기", "desc": "스위치를 뽑아 특정 장치의 전기를 끊는 안전 부품"}],
 3: [{"sentence": 3, "term": "연료 밀도", "desc": "연료 1리터의 무게. 이 값을 곱해야 리터가 킬로그램이 됩니다"}, {"sentence": 9, "term": "비행기관사", "desc": "조종사 옆에서 연료와 엔진을 관리하던 승무원"}],
 5: [{"sentence": 6, "term": "승강계", "desc": "비행기가 얼마나 빨리 오르내리는지 보여 주는 계기"}, {"sentence": 7, "term": "램 에어 터빈", "desc": "바람의 힘으로 돌아 비상용 전기와 유압을 만드는 장치"}],
 6: [{"sentence": 3, "term": "노트", "desc": "배와 비행기의 속도 단위. 1노트는 시속 약 1.85킬로미터"}, {"sentence": 4, "term": "활공비", "desc": "높이 1을 잃는 동안 앞으로 가는 거리. 12대 1이면 12배"}],
 7: [{"sentence": 4, "term": "포워드 슬립", "desc": "비행기를 옆으로 미끄러뜨려 공기 저항을 키우고 고도를 빠르게 낮추는 조종법"}],
}
for i, s_ in enumerate(S, 1):
    s_["mood"] = MOODS[i - 1]
    if i in TERMS:
        s_["terms"] = TERMS[i]

import deep_en
deep_en.apply(S, {
 "titles": ["A new jet with both engines dead", "The broken fuel gauge", "The kilogram and pound trap", "The same math, repeated in Ottawa", "The alarm at 41,000 feet", "The glider pilot's calculation", "Landing on a racetrack", "Hero, discipline, and the plane afterwards"],
 "kw": {"엔진 두 개 정지": "Both engines out", "47번째 767": "The 47th Boeing 767", "연료계 결함": "Faulty fuel gauge", "계기판 먹통": "Dead cockpit display",
        "0.803 대 1.77": "0.803 vs 1.77", "필요량의 절반": "Half the fuel needed", "11,430리터": "11,430 liters", "입력 20,400kg": "20,400 kg entered",
        "연료 압력 경보": "Fuel pressure alarm", "모든 엔진 정지": "All engines stopped", "글라이더 조종사": "A glider pilot", "윈니펙 불가": "Winnipeg out of reach",
        "포워드 슬립": "Forward slip", "17분 만에 착륙": "Landed after 17 minutes", "강등과 정직": "Demotion and suspension", "국제항공연맹 디플로마": "FAI diploma"},
 "terms": {"연료량 지시 장치": ("Fuel quantity indicator", "Shows how much fuel is left in each tank"), "회로 차단기": ("Circuit breaker", "A safety switch that cuts power to a system"),
           "연료 밀도": ("Fuel density", "Weight per liter; needed to convert liters to kilograms"), "비행기관사": ("Flight engineer", "Crew member who once managed fuel and engines"),
           "승강계": ("Vertical speed indicator", "Shows how fast the plane climbs or descends"), "램 에어 터빈": ("Ram air turbine", "A wind-driven backup source of electric and hydraulic power"),
           "노트": ("Knot", "Speed unit; 1 knot is about 1.85 km/h"), "활공비": ("Glide ratio", "Distance covered per unit of height lost; 12:1 means 12 times"),
           "포워드 슬립": ("Forward slip", "Flying sideways to add drag and lose altitude fast")}})
data = {
 "manual": True, "style": "story", "n": len(S), "minutes": 9.0, "created": time.strftime("%Y-%m-%d %H:%M"), "instruction": "수작업 대본(김리 글라이더)", "sections": S,
 "intro_text": "연료가 절반뿐인 여객기가 41,000피트에서 엔진 두 개를 모두 잃었습니다. 조종사들은 어떻게 17분을 더 날았고, 어디에 내려앉았을까요? 이 영상은 사고의 씨앗이 된 연료 계산, 엔진이 멈춘 순간의 조종실, 글라이더 조종사의 판단, 그리고 그 뒤에 벌어진 일을 순서대로 따라갑니다.",
 "outro_text": "연료 계산에서 파운드를 킬로그램으로 잘못 읽은 순간부터, 17분의 활공과 경주장 착륙까지. 69명은 한 사람의 영웅이 아니라, 서로 다른 경험을 가진 두 조종사의 판단 덕분에 살아남았습니다. 다음에도 놓치지 않을 만한 사건 이야기로 돌아오겠습니다.",
 "thumb": {"banner": "엔진 두 개가 멈췄다", "big": "연료 절반뿐인 767", "count": "17분 활공 · 69명 전원 생존"},
}
# 검증: 모든 anim 숫자가 해당 섹션 대본에 있는지
ok = True
for i, s in enumerate(S, 1):
    for a in s.get("anim") or []:
        v = A.verify(a, s["narration"])
        print(i, a["kind"], v)
        ok &= v
import re
for i, s in enumerate(S, 1):
    n = len(re.sub(r"\s", "", s["narration"]))
    ns = len([x for x in re.split(r"(?<=[.!?])\s+", s["narration"].strip()) if x])
    print(i, s["title"], n, "자", ns, "문장")
if "--write" in sys.argv and ok:
    d = json.load(open("deep_db.json", encoding="utf-8"))
    d["1037"] = data
    json.dump(d, open("deep_db.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("saved")
