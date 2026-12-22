#!/usr/bin/env python3
"""Derive a compact installer from a verified build ZIP."""
import argparse
import hashlib
import io
import json
import re
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


TOOLS = {'install_steamdeck.py', 'steamdeck_updater.py', 'sync_data.py',
         'compile_curriculum.py', 'import_fat.py', 'build_input_font.py'}
DOCUMENTS = {'数据同步.md', '本机输入校准.md', '本机课题证据格式.md',
             '实时教练交互-v0.4.md', '训练内容.md'}
ATTRIBUTION = {'data/font-provenance.json', 'data/research/command-catalog-provenance.json',
               'data/research/native-adapter-provenance.json'}
REQUIRED = {'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'data/sources.lock.json',
            'data/vendor/FAT/LICENSE', 'data/vendor/SF6_Tools-LICENSE',
            'data/vendor/LabMonsterCapture-LICENSE', 'reframework/autorun/FootworkCoach.lua',
            'reframework/data/FootworkCoach/knowledge_pack.json',
            'reframework/data/FootworkCoach/move_reference.json',
            'reframework/data/FootworkCoach/command_candidates.json',
            'reframework/data/FootworkCoach/SF6_Tools-LICENSE',
            'reframework/data/FootworkCoach/LabMonsterCapture-LICENSE',
            'reframework/fonts/FootworkCoach-NotoSansCJKsc-LICENSE.txt',
            'reframework/fonts/FootworkCoach-NotoSansCJKsc-Regular.otf'}
REQUIRED |= {f'tools/{name}' for name in TOOLS - {'build_input_font.py', 'import_fat.py'}}
METADATA = {'manifest.json', 'validation.json'}


INSTALL = '''# Steam Deck 安装、升级与卸载

请先关闭游戏，并确认 SF6 已装有与当前游戏版本兼容的官方 REFramework（游戏目录中已有 StreetFighter6.exe 和 dinput8.dll）。

若之前安装了开发采集助手，请先通过开发工具移除临时 QA。保留一份未修改的安装包，游戏更新后可重新运行安装器刷新实测版本标记。

请解压至空目录，再进入包含 tools/ 和 reframework/ 的目录。安装前会检查清单及文件完整性。默认安装同时配置用户级资料更新服务。

```sh
python3 tools/install_steamdeck.py
```

仅安装本地教练时使用以下命令。游戏可离线使用已附带的资料。

```sh
python3 tools/install_steamdeck.py --no-updater
```

自定义 Steam 库可通过 `--game-dir` 指定游戏目录，更新器目录可通过 `--support-dir` 指定。升级时关闭游戏并以同一参数重新执行安装命令，安装器备份已存在的同名文件并保留非空的本机设置、课题、输入校准和观察记录。备份位置见安装输出。若需要停用已有的更新器，请先在终端运行 `systemctl --user disable --now sf6-coach-update.service`。

## 卸载

关闭游戏后，在解压目录运行以下命令。自定义安装路径请传入安装时相同的 `--game-dir` 和 `--support-dir`。卸载器会先备份教练文件及本机设置，保留自定义更新器目录中的其他文件。更新服务路径与安装记录不一致时会停止操作。

```sh
python3 tools/install_steamdeck.py --uninstall
```

游戏、官方 REFramework 和其他 Mod 保留在原目录。重新安装需再次运行安装器。重装不会自动导入备份。要恢复个人设置，先关闭游戏，备份当前配置，再从卸载输出的备份目录下 `data/FootworkCoach` 选取需要的 `lesson_config.json`、`user_config.json` 和 `lesson_profiles.json`，复制到游戏目录的 `reframework/data/FootworkCoach`。仅在相同游戏版本和手柄配置下恢复 `input_calibration.json`。
'''


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_build(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) == len({n.casefold() for n in names}), 'duplicate ZIP path')
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            require(not path.is_absolute() and str(path) == info.filename and '..' not in path.parts
                    and '\\' not in info.filename and ':' not in info.filename
                    and not info.is_dir() and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG),
                    f'unsafe ZIP path: {info.filename}')
        require(METADATA <= set(names), 'build manifest and validation are required')
        manifest = json.loads(archive.read('manifest.json'))
        require(isinstance(manifest, dict) and set(names) == set(manifest) | METADATA
                and not METADATA & set(manifest), 'build manifest inventory differs')
        require(REQUIRED <= set(manifest), f'missing install dependencies: {sorted(REQUIRED - set(manifest))}')
        payloads = {}
        for name, expected in manifest.items():
            content = archive.read(name)
            require(digest(content) == expected, f'build SHA256 mismatch: {name}')
            payloads[name] = content
        validation_raw = archive.read('validation.json')
        validation = json.loads(validation_raw)
        version = validation.get('runtime_version', '')
        stable = validation.get('release_status') == 'stable'
        if stable:
            entry = payloads.get('reframework/autorun/FootworkCoach/lesson_runtime.lua', b'')
            require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version)
                    and f"local M={{version='{version}'}}".encode() in entry
                    and validation.get('acceptance_status') == 'offline_verified_device_report_separate',
                    'stable build runtime or verification mismatch')
        else:
            require(validation.get('release_status') == 'development_candidate' and '-dev.' in version
                    and validation.get('acceptance_status') == 'in_game_acceptance_pending',
                    'expected verified offline development build')
        require(type(validation.get('total_passed')) is int and validation['total_passed'] > 0,
                'missing offline verification')
        require(re.fullmatch(r'[\w.-]+', validation.get('runtime_version', ''), re.ASCII), 'invalid runtime version')
        # Both the pinned lock and the updater's optional snapshot must have the
        # original public source files that their local entries name.
        for lock in ('data/sources.lock.json', 'data/vendor/sources.snapshot.json'):
            if lock in payloads:
                for entry in json.loads(payloads[lock])['files']:
                    name = 'data/vendor/' + entry['local']
                    require(name in payloads, f'updater source missing: {name}')
        return payloads, validation_raw, validation, digest(archive.read('manifest.json'))


def included(name):
    path = PurePosixPath(name)
    runtime_module = (name.startswith('reframework/autorun/FootworkCoach/') and path.suffix == '.lua'
                      and not path.name.lower().startswith(('qa_', 'qa-', 'aaa_', 'zz_')))
    return (name in REQUIRED or name in ATTRIBUTION or runtime_module or name.startswith('data/vendor/')
            or name == 'reframework/fonts/FootworkCoach-Inputs.ttf'
            or path.parent == PurePosixPath('tools') and path.name in TOOLS
            or path.parent == PurePosixPath('docs') and path.name in DOCUMENTS)


def user_readme(source, version, original):
    headers = {'对战中使用', '训练场与录像操作', '离线内容与证据'}
    sections = re.split(r'(?m)^## ', source.decode('utf-8'))
    selected = [section for section in sections[1:] if section.splitlines()[0] in headers]
    require(selected, 'source README is missing usage sections')
    intro = (f'# SF6 训练教练 {version} 精简安装包\n\n'
             '安装、升级与卸载见 [安装指南](INSTALL.md)。本包保留游戏运行文件、资料更新器、公共来源文件及许可。'
             '完整开发与研究源码见同一构建的完整源包。离线构建检查见 validation.json，实机测试结果按安装包 SHA256 单独记录。\n\n'
             f'本包来源为 `{original}`，完整输入 SHA256 见 compaction.json。\n\n')
    return (intro + ''.join('## ' + section for section in selected)).encode()


def compact_package(source, output_dir):
    source = Path(source).resolve()
    output_dir = Path(output_dir).resolve()
    require(not output_dir.exists(), 'output directory must be new')
    raw = source.read_bytes()
    payloads, validation_raw, validation, manifest_sha = read_build(raw)
    selected = {name: content for name, content in payloads.items() if included(name)}
    selected['README.md'] = user_readme(payloads['README.md'], validation['runtime_version'], source.name)
    selected['INSTALL.md'] = INSTALL.encode()
    selected['compaction.json'] = encoded(dict(source_file=source.name, source_sha256=digest(raw),
        source_manifest_sha256=manifest_sha, source_validation_sha256=digest(validation_raw),
        runtime_version=validation['runtime_version'], source_files=len(payloads),
        removed_files=sorted(set(payloads) - set(selected)),
        generated_files=['README.md', 'INSTALL.md', 'compaction.json']))
    manifest = {name: digest(content) for name, content in sorted(selected.items())}
    selected['validation.json'] = validation_raw
    selected['manifest.json'] = encoded(manifest)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    filename = f"SF6-Training-Coach-{validation['runtime_version']}-compact.zip"
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temp:
        stage = Path(temp) / 'package'
        stage.mkdir()
        output = stage / filename
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, content in sorted(selected.items()):
                archive.writestr(name, content)
        with zipfile.ZipFile(output) as archive:
            require(set(archive.namelist()) == set(selected) and len(archive.namelist()) == len(selected)
                    and archive.testzip() is None, 'compact ZIP readback failed')
            require(all(archive.read(name) == content for name, content in selected.items()), 'compact ZIP payload changed')
        require(not output_dir.exists(), 'output directory already exists')
        stage.rename(output_dir)
    return output_dir / filename


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Flat installation ZIP from tools/build.py')
    parser.add_argument('output_dir', type=Path, help='New directory for the compact ZIP')
    arguments = parser.parse_args()
    result = compact_package(arguments.source, arguments.output_dir)
    print(json.dumps({'archive': str(result), 'bytes': result.stat().st_size,
                      'sha256': digest(result.read_bytes())}, ensure_ascii=False))
