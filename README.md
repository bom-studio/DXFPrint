# DXF PDF Splitter (Phase 1)

DXF 파일에서 도곽(프레임)을 자동 감지하는 도구입니다.  
이번 1차 단계에서는 **DXF 로딩 · 진단 · 전체 미리보기 · 프레임 검출**에 집중합니다.

## 설치

```bash
pip install -r requirements.txt
```

## 사용법

### 1. DXF 진단 + 전체 미리보기

```bash
python main.py --input "sample.dxf" --output "./output" --diagnose-dxf
```

출력:
- 콘솔에 엔티티 통계, bbox, 실패 개수 등 진단 로그
- `output/debug/{파일명}_full_preview.png` — 전체 도면 미리보기

### 2. 프레임 검출 (detect-only)

```bash
python main.py --input "sample.dxf" --output "./output" --detect-only
```

출력:
- `output/detection_result.json` — 검출 결과
- `output/debug/{파일명}_full_preview.png` — 전체 미리보기
- `output/debug/{파일명}_detected_frames.png` — 프레임 오버레이 디버그 이미지

### 3. GUI 미리보기

```bash
python main.py --input "sample.dxf" --output "./output" --gui
```

또는:

```bash
python main.py --input "sample.dxf" --output "./output" --gui
```

GUI 기능:
- DXF 파일 열기
- 전체 미리보기 표시
- Run Detection — 프레임 검출 및 오버레이
- 좌/우 패널에 진단 정보 및 프레임 목록

### 검출 파라미터 조정

```bash
python main.py --input "sample.dxf" --output "./output" --detect-only \
  --min-width 100 --min-height 100 \
  --min-frame-area-ratio 0.01 --max-frame-area-ratio 0.9
```

### 작은 도면(상세도) 프레임 검출

오른쪽 끝 상세도처럼 전체 대비 면적이 작은 프레임을 검출하려면:

```bash
python main.py --input "samples/test.dxf" --output "./output" --detect-only \
  --small-frames \
  --min-frame-area-ratio-small 0.00002 \
  --small-frame-entity-count 3
```

GUI에서는 **Detect small frames** 체크 후 Run Detection.

작은 프레임 판정 기준:
- 닫힌 LWPOLYLINE/POLYLINE/LINE 직사각형
- FRAME/BORDER 등 도곽 레이어 또는 내부 엔티티 충분
- 같은 행(row) 정렬 + 기존 프레임과 overlap 없음
- 완화된 area ratio / 최소 크기 기준 적용

## 프로젝트 구조

```
dxfTopdf/
├── main.py
├── requirements.txt
├── README.md
└── src/
    ├── common/          # 모델, bbox 유틸, JSON I/O
    ├── dxf_pipeline/    # DXF 로딩, 미리보기, 프레임 검출
    ├── gui/             # PySide6 GUI
    └── cli/             # CLI 명령
```

## 프레임 검출 원리

1. **LWPOLYLINE / POLYLINE**: 닫힌 축정렬 직사각형 후보 추출
2. **LINE**: 동일 레이어의 수평/수직 LINE 4개 조합으로 직사각형 탐색
3. **INSERT**: 블록 내부의 polyline 프레임 후보 (변환 적용)
4. **필터링**: 너무 작은/큰 박스, IoU 중복, containment 제거 (sibling 프레임 유지)

## 개별 PDF export

### 전체 실행 (detect + PDF export, 기본)

```bash
python main.py --input "samples/test.dxf" --output "./output"
```

### export-only (JSON 수정 후 PDF만 재생성)

```bash
python main.py --input "samples/test.dxf" --output "./output" --export-only --detection-json "./output/detection_result.json"
```

### export 옵션

```bash
python main.py --input "samples/test.dxf" --output "./output" \
  --export-only --detection-json "./output/detection_result.json" \
  --rotate-portrait --margin 10 --include-frame
```

출력: `output/extracted/{파일명}_sheet_01.pdf`, `_sheet_02.pdf`, ...

- PDF는 DXF 엔티티를 matplotlib PDF backend로 **벡터 렌더링** (PNG crop 아님)
- 세로 도면(height > width)은 기본적으로 **시계 방향 90° 회전** 후 저장 (`--no-rotate-portrait`로 비활성화)

## 라이선스

MIT (프로젝트 용도에 맞게 조정 가능)
