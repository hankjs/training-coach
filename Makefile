.DEFAULT_GOAL := help
HOST ?= 127.0.0.1
PORT ?= 5173
PREVIEW_PORT ?= 4173
NDK_HOME = $(ANDROID_HOME)/ndk/29.0.13846066

.PHONY: help install clean web build pages preview test data films mac mac-install mac-dev desktop-dev check-bundle-id android-setup android

help: ## 查看常用命令
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  make %-18s %s\n", $$1, $$2}' Makefile

install: ## 按锁文件安装前端依赖
	cd footwork-mobile && npm ci

clean: ## 清理 Web、macOS 和 Android 构建产物及项目内编译缓存
	cd footwork-mobile && rm -rf dist pages-dist desktop-dist \
		node_modules/.vite node_modules/.vite-temp src/library.json __pycache__ \
		src-tauri/target src-tauri/gen/schemas \
		Fenjue-[0-9]*-arm64.apk
	cd footwork-mobile/src-tauri/gen/android && rm -rf \
		build .gradle buildSrc/build buildSrc/.gradle app/build \
		tauri.settings.gradle app/tauri.build.gradle.kts app/tauri.properties \
		app/proguard-tauri.pro app/src/main/assets/tauri.conf.json \
		app/src/main/java/studio/hank/sf6/generated \
		app/src/main/jniLibs/*/libfootwork_lib.so

web: ## 启动 Web 开发服务，可用 PORT=5175 指定端口
	cd footwork-mobile && npm run dev -- --host "$(HOST)" --port "$(PORT)" --strictPort

pages: ## 构建 GitHub Pages 发布版，动图从 main 分支加载
	cd footwork-mobile && npm run build -- --mode pages
	@printf '\n构建完成，部署后访问 https://hankjs.github.io/training-coach/\n'

build: ## 构建包含本地资源的 Web 静态文件到 footwork-mobile/dist
	cd footwork-mobile && npm run build

preview: ## 本地预览已构建的 Web 版本，默认端口 4173
	cd footwork-mobile && npm run preview -- --host "$(HOST)" --port "$(PREVIEW_PORT)" --strictPort

test: data ## 刷新数据后运行全部前端测试
	cd footwork-mobile && npm test

data: ## 刷新招式、连段和沙盘数据
	cd footwork-mobile && npm run predev

films: ## 补下载缺失的判定动图并刷新资料库
	cd footwork-mobile && python3 download_films.py && node library.mjs

desktop-dev: mac-dev

mac-dev: ## 启动 macOS 开发窗口，使用端口 5174
	cd footwork-mobile && cargo tauri dev

mac: ## 打包 macOS 应用并校验 Bundle ID
	cd footwork-mobile && cargo tauri build --bundles app
	$(MAKE) check-bundle-id

mac-install: mac ## 打包、校验并安装到 /Applications
	cd footwork-mobile && sh mac-bundle.sh install

check-bundle-id: ## 检查 macOS 应用标识和签名
	cd footwork-mobile && sh mac-bundle.sh check

android-setup: ## 安装 Android ARM64 Rust 编译目标
	rustup target add aarch64-linux-android

android: ## 打包 Android ARM64 调试 APK
	cd footwork-mobile && NDK_HOME="$(NDK_HOME)" npm run android
