.PHONY: install dev dev-web test lint format typecheck build build-web build-dist docker-up docker-mysql-up clean

install:            ## 安装后端依赖
	pip install -e ".[dev]"

dev:                ## 本地开发（SQLite + mock 设备 + mock LLM）
	PHONEPILOT_DEVICE_BACKEND=mock PHONEPILOT_LLM_PROVIDER=mock \
	PHONEPILOT_DATABASE_URL=sqlite:///./data/dev.db \
	PHONEPILOT_SECRET_KEY=dev-secret \
	python -m phonepilot standalone

dev-real:           ## 本地开发（真机 adb + 真 LLM，需 .env）
	python -m phonepilot standalone

dev-web:            ## 前端开发（需另开 make dev）
	cd frontend && npm install && npm run dev

test:               ## 后端测试（mock 设备/LLM）
	PHONEPILOT_DEVICE_BACKEND=mock PHONEPILOT_LLM_PROVIDER=mock pytest -q

lint:               ## ruff 静态检查
	ruff check .

format:             ## ruff 自动修复格式
	ruff check . --fix

typecheck:          ## mypy
	mypy phonepilot

build-web:          ## 构建前端（产物在 frontend/dist，FastAPI 会自动挂载）
	cd frontend && npm install && npm run build

build-dist: build-web  ## 打包 sdist + wheel
	python -m build

docker-up:          ## standalone Docker（SQLite）
	docker compose up -d --build

docker-mysql-up:    ## standalone Docker（MySQL）
	docker compose -f docker-compose.mysql.yml up -d --build

clean:
	rm -rf dist build *.egg-info .pytest_cache .ruff_cache .mypy_cache data frontend/dist
	find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
