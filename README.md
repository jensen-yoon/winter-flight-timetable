# 2026 동계 항공 시간표

2026 동계 정기편(2026.10.25 ~ 2027.03.27) 시간표를 메뉴 4개(김해 / 대한항공·진에어 / 협정 항공사 / 아시아나·에어부산·에어서울)로 보여주는 정적 페이지.

```
site/index.html        화면 (탭·필터·렌더링 전부, 외부 라이브러리 없음)
site/schedule.json     가공 데이터 (build.py 산출물 — 직접 고치지 말 것)
data/airports.json     공항코드 → [한글명, 지역] 마스터 (수작업 관리)
data/raw/kac.json      한국공항공사 원자료
data/raw/icn.json      인천공항 원자료
scripts/fetch_kac.py   한국공항공사 수집
scripts/fetch_icn.py   인천공항 수집
scripts/build.py       raw → site/schedule.json
```

Python 3 표준 라이브러리만 쓴다. 인증·키 불필요.

## 로컬에서 보기

```bash
python3 -m http.server -d site
```

`file://`로 열면 `fetch('schedule.json')`이 막히므로 반드시 HTTP 서버로 연다. → http://localhost:8000/#pus

## 데이터 갱신

저장소 루트에서 차례로:

```bash
python3 scripts/fetch_kac.py     # data/raw/kac.json  (약 1~2분, 공항 14+7곳 조회)
python3 scripts/fetch_icn.py     # data/raw/icn.json
python3 scripts/build.py         # site/schedule.json, 행 수·항공사별 건수 출력
git diff --stat                  # 바뀐 양 확인
```

- `build.py`는 수집일(`fetched`)보다 먼저 끝난 기간을 뺀다. 같은 날 다시 돌리면 결과가 바이트 단위로 같다.
- `경고: data/airports.json에 없는 공항코드 [...]`가 나오면 신규 취항지다. `data/airports.json`에 `"코드": ["한글명", "지역"]`을 추가하고 다시 빌드한다. 지역은 국내, 일본, 중국, 대만·홍콩·몽골, 동남아, 서남아·중앙아·중동, 유럽, 미주, 대양주·괌 중 하나다.

### 출처

| 자료 | 엔드포인트 | 비고 |
|---|---|---|
| 한국공항공사 | `POST https://www.airport.co.kr/gimhae/ajaxf/frFlightSchSvc/getFilghtSch{Domestic,International}.do` | 폼: `pSelType=&pAirport=<코드>&pAirline=&pIotype=OUT\|IN&pAgent=&pFightNum=` |
| 인천공항 출발 | `POST https://www.airport.kr/depReg/ap_ko/getPasRegSchList.do` | 폼: `layout=61705f6b6f40403837304040666e637431&airportCode=ALL` |
| 인천공항 도착 | `POST https://www.airport.kr/arrReg/ap_ko/getPasRegSchList.do` | 폼: `layout=61705f6b6f40403837334040666e637431&airportCode=ALL` |

인천공항은 화면(`ap_ko/870`, `873/subview.do`)이 부르는 JSON 엔드포인트를 그대로 쓴다. 브라우저 자동화는 필요 없다. `layout` 값은 각 화면 HTML의 `<input name="layout">`에서 가져온 것이다. 응답이 HTML 오류 페이지로 오면 화면을 다시 열어 이 값이 바뀌었는지 확인한다.

macOS의 python.org 설치본은 CA 인증서 묶음이 없어 `CERTIFICATE_VERIFY_FAILED`가 날 수 있다. 그래서 수집 스크립트는 `/etc/ssl/cert.pem`을 쓴다(검증은 그대로 한다).

## 가공 규칙 (build.py)

- **대상 항공사**: KE·LJ·OZ·BX·RS와 대한항공 협정사(`PARTNERS`)의 모든 국내 공항 발착편. 기존 탭 3개는 화면에서 항공사로 거른다. 협정사 편은 김해 탭과 협정 항공사 탭에 쓰인다(협정 69곳 = `PARTNERS`에서 KE·LJ 제외).
- **협정사 운항사 판정** (`judge_partners`): 인천 자료는 전 항공사를 모아 같은 구간·시각에 겹치는 편을 비교한다. 주력사 운항편이나 번호가 더 작은 편과 겹치면 공동운항으로 빼되, 본국 공항 노선이고 왕복 짝이 겹치지 않으면 우연히 시각이 같은 실제 운항편으로 남긴다. 본국 노선이 아니거나 5000번 이상이면 `ck`를 붙여 "운항사 확인 필요"로 표시한다. 공항공사 자료는 운항사 편명만 있어 그대로 쓴다.
- **코드셰어 제외** (`operated`): KE 5000~7999, LJ 5000 이상, OZ 6000 이상·7251·7473을 뺀다. BX·RS는 전부 남긴다.
  공항공사 **국내선 목록에는 적용하지 않는다**. 국내선 LJ 6xxx·7xxx와 OZ 8xxx는 자사 운항 편명이다. 인천 연결 내항기의 OZ 97xx(KE14xx 코드셰어)는 인천 자료에서 걸러진다.
- **국내선 판정**: 출발지와 도착지가 모두 `국내`면 `t=D`다. 인천↔김해·대구 연결편이 여기에 해당한다.
- **병합**: 편명·구간·기간·요일이 같으면 한 행으로 합치고 시각·터미널을 서로 채운다. 두 자료의 기간 분할이 다르면 인천 쪽 행(터미널 있음)을 기준으로 삼는다. 그 기간·요일을 포함하는 공항공사 행에서 시각을 가져오고, 쓴 공항공사 행은 버린다.
- **정렬**: 항공사, 출발, 도착, 시각, 편명, 시작일, 종료일, 요일 순.

## 날짜별 운항 현황 대조 (2026-12-23 전수조사)

정기 스케줄만 쓰면 빠지는 편이 있어, 매일 공항의 날짜별 운항 현황(오늘~6일 뒤)과 대조한다.

- `scripts/fetch_daily.py`: 인천(운항사 Master·공동운항 Slave 구분 포함)과 한국공항공사 14개 공항의 날짜별 현황을 받는다.
- `scripts/build.py`: 정기 스케줄에 공동운항 편명만 있고 운항사 편명이 없으면 되돌린다(DL7831 → KE005, DL7832 → KE006, MF9018 → KE125). 운항사 구분이 현황에 있으면 추정 대신 그것을 따른다. 진에어 5000번대(LJ5215~5218 증편)를 공동운항으로 보고 빼던 규칙은 없앴다.
- `scripts/daily.py`: 현황에만 있는 편은 더하고(`ck`='2'), 시각이 바뀐 날과 뜨지 않는 날을 고친다. 고친 뒤에도 차이가 남으면 `update.py`가 배포를 멈춘다. 결과는 `logs/update.log`에 남는다.
- 한계: 일주일보다 뒤의 증편은 정기 스케줄에 올라오거나 일주일 안으로 들어와야 보인다.

## 아시아나 통합 (2026-12-17)

- 12/17 출발편부터 공항 자료에 아시아나(OZ) 편이 대한항공(KE) 편명으로 나온다. 12/15 수집본의 아시아나 노선 117개는 모두 대한항공 편으로 이어진다(12/21 확인).
- `site/oz-legacy.json`: 12/15 수집본의 아시아나 편 가운데 노선·출발·도착 시각이 같은 대한항공 편(193개 편명). 통합 전부터 있던 대한항공 편과 시각이 겹치는 11행은 뺐다. 화면은 대한항공 편 옆에 "구 OZ…"를 붙이고, OZ 편명으로 검색되게 한다. 한 번 만든 고정 파일이라 매일 갱신하지 않는다. 시즌이 끝나면(2027-03-27) 지워도 된다.
- 세 번째 탭(`#oz-bx-rs`)은 이름을 "에어부산·에어서울"로 바꾸고 BX·RS만 보여준다. 주소는 예전 링크가 깨지지 않게 그대로 둔다.

## 잔여석 확인 (대한항공·진에어 편)

시간표의 대한항공·진에어 줄에 "잔여석 확인 ↗" 링크가 있다. 누르면 바로 항공사 조회 화면이 새 탭(성인 9명, 선택 날짜 이후 첫 운항일)으로 열리고, 그 줄 아래에 인원을 좁혀 가는 패널이 펼쳐진다(한 번에 하나, "닫기"로 접음). 이 페이지는 항공사에 아무것도 보내지 않고, 이용자 브라우저에서 항공사 조회 화면을 새 탭으로 연다.

- 대한항공: `https://www.koreanair.com/booking/search?bookingType=R&tripType=OW&departure=ICN&arrival=NRT&departureDate=2026-12-20&adults=9&cabinClass=Y` 형식으로 출발·도착·날짜·인원·일반석이 채워진다(2026-12-06 확인, 공개 문서가 없는 형식이라 바뀔 수 있다). 검색 버튼은 이용자가 누른다.
- 진에어: Cloudflare가 자동 브라우저를 막아 주소 형식을 확인하지 못했다. 예매 첫 화면만 열고 넣을 값을 보여준다.
- 결과(운임이 나옴/매진)를 누르면 다음 인원을 9 → 4 → 6 → 7 → 8처럼 절반씩 좁혀 알려준다(최대 5번). 판매 가능 좌석 기준이라 실제 빈자리와 다를 수 있다.
- 자동 조회(서버나 스크립트가 항공사 사이트를 반복 조회)는 약관·업무방해·데이터 보호 문제로 만들지 않는다.

## 매일 자동 갱신

`scripts/update.py`가 수집 → 가공 → 검증 → Vercel 배포를 한 번에 한다(약 1분 이내). 2026-12-02부터 GitHub Actions가 매일 06:30에 실행하고, 실패하면 12:30, 19:30에 다시 시도한다(오늘 성공했으면 건너뜀). 아래 "GitHub에서 함께 고치기"를 본다.

- Mac launchd 갱신은 2026-12-02에 껐다. 등록 파일은 `backup/com.winter-flight-timetable.update.plist`에 있다(다시 켜려면 `~/Library/LaunchAgents/`로 옮기고 `launchctl bootstrap gui/$(id -u) <파일>`). GitHub와 함께 켜지 않는다.
- 기록: `logs/update.log`, 마지막 결과: `logs/last.json`, 직전 자료: `data/prev/schedule.json`
- 앞으로 7일의 편수를 이전 자료와 비교해 항공사(5개)·공항(4곳) 중 하나라도 85% 미만이거나 125%를 넘으면 올리지 않고 알림을 띄운다. 형식 오류나 수집 실패도 올리지 않는다.
- 편수 변화가 실제 변경이면 Actions에서 `force`로 실행한다.
- 인천공항 자료는 종료일이 오늘인 기간을 당일에 미리 뺀다. 그래서 오늘까지 운항하는 인천 편은 직전 자료에서 이어 붙인다(`carry_last_day`). 이 때문에 `build.py`만 돌린 결과와 다를 수 있으니 갱신은 `update.py`로 한다.
- 갱신 때 `site` 폴더 전체가 올라간다. 화면을 고치는 중이면 자동 실행 시각에 주의한다.
- claude.ai 아티팩트는 자동으로 갱신되지 않는다.

## GitHub에서 함께 고치기

GitHub 비공개 저장소에 올리고, 초대받은 사람이 고쳐서 `main`에 올리면 반영된다(`.github/workflows/update.yml`).

- `site/index.html`을 고쳐 올리면 바로 Vercel에 배포된다.
- 매일 한국 시각 06:30·12:30·19:30에 GitHub가 `update.py`를 실행한다. 오늘 성공했으면 건너뛴다. 바뀐 자료(`site/schedule.json`, `data/prev/`, `logs/last.json`, `logs/update.log`)는 GitHub가 저장소에 다시 올린다. 고치기 전에 먼저 최신본을 받는다.
- 수동 실행: 저장소 Actions → 시간표 갱신 → Run workflow (`again` 다시 갱신, `no-deploy` 검증만, `force` 편수 급변 무시).
- 저장소 비밀값 `VERCEL_TOKEN`(Vercel 토큰)이 있어야 배포된다. 토큰은 파일이나 코드에 넣지 않는다.
- 실패하면 GitHub가 메일로 알린다.
- 저장소: https://github.com/jensen-yoon/winter-flight-timetable (비공개). Vercel 팀·프로젝트 ID는 워크플로의 `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`에 있다(팀 전용 토큰은 이것 없이 "User not found"로 실패).

## 공개 배포 (Vercel)

공개 주소: https://winter-flight-timetable.vercel.app (프로젝트 `winter-flight-timetable`, 팀 `jensen-yun`). `site` 폴더만 올린다. 데이터는 매일 자동으로 올라가고, 화면을 고쳤으면 다시 올린다.

```bash
PATH="$HOME/.local/node/bin:$PATH" vercel deploy site --prod --project winter-flight-timetable --yes --verify
```

## 검증 기준 (2026-11-29 수집본)

- `build.py`: 3,192행 (KE 1358, LJ 528, BX 306, OZ 259, RS 104, OAL 637). 협정사 확장 전 2,585행은 그대로 포함된다.
- 화면 기본값은 국제선이다. 아래는 "국제·국내"를 고른 값이다. 운항일 2026-11-29 기준 화면: 김해 탭 120편, 대한항공·진에어 탭 536편, 아시아나·에어부산·에어서울 탭 347편
