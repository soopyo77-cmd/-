"""버셀이 실행하는 입구 파일. 프로젝트의 app.py에 있는 Flask 앱을 그대로 불러와요."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402,F401  (버셀은 'app'이라는 이름을 찾아서 실행해요)
