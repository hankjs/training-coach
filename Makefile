# Keep the original default: running make starts the web dev server.
.DEFAULT_GOAL := web
HOST ?= 127.0.0.1
PORT ?= 5173
PREVIEW_PORT ?= 4173
NDK_HOME = $(ANDROID_HOME)/ndk/29.0.13846066

.PHONY: help install web build preview test data films desktop desktop-dev check-bundle-id android-setup android

help: ## 查看常用命令
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  make %-18s %s\n", $$1, $$2}' Makefile

install: ## 按锁文件安装前端依赖
	cd footwork-mobile && npm ci

web: ## 启动 Web 开发服务，可用 PORT=5175 指定端口
	cd footwork-mobile && npm run dev -- --host "$(HOST)" --port "$(PORT)" --strictPort

build: ## 构建 Web 静态文件到 footwork-mobile/dist
	cd footwork-mobile && npm run build

preview: ## 本地预览已构建的 Web 版本，默认端口 4173
	cd footwork-mobile && npm run preview -- --host "$(HOST)" --port "$(PREVIEW_PORT)" --strictPort

test: data ## 刷新数据后运行全部前端测试
	cd footwork-mobile && npm test

data: ## 刷新招式、连段和沙盘数据
	cd footwork-mobile && npm run predev

films: ## 补下载缺失的判定动图并刷新资料库
	cd footwork-mobile && python3 download_films.py && node library.mjs

desktop-dev: ## 启动 macOS 开发窗口，使用端口 5174
	cd footwork-mobile && cargo tauri dev

desktop: ## 打包 macOS 应用并校验 Bundle ID
	cd footwork-mobile && cargo tauri build --bundles app
	$(MAKE) check-bundle-id

# Keep the installed identity stable across display-name and version changes.
check-bundle-id: ## 检查 macOS 应用标识和签名
	@cd footwork-mobile && set -e; \
	expected=studio.hank.sf6; \
	name=$$(plutil -extract productName raw src-tauri/tauri.conf.json); \
	app="src-tauri/target/release/bundle/macos/$$name.app"; \
	id=$$(plutil -extract CFBundleIdentifier raw "$$app/Contents/Info.plist"); \
	if [ "$$id" != "$$expected" ]; then \
		echo "Bundle ID 应为 $${expected}，实际为 $$id" >&2; exit 1; \
	fi; \
	codesign --verify --strict -R="identifier \"$$expected\"" "$$app"; \
	echo "Bundle ID $$id"

android-setup: ## 安装 Android ARM64 Rust 编译目标
	rustup target add aarch64-linux-android

android: ## 打包 Android ARM64 调试 APK
	cd footwork-mobile && NDK_HOME="$(NDK_HOME)" npm run android
