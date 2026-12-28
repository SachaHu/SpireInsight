"""Local trial launcher. Never starts or continues a run."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / 'private' / 'steam-passive' / '.venv' / 'Scripts' / 'python.exe'
NOTES = ROOT / 'private' / 'strategy-notebook.html'
MENU = """
SpireInsight   0.2.0-alpha.8-dev  ·  本机试用

  1   游戏内解释     打开 Steam 游戏库
  2   决策工作台     复盘、实验和按需 AI 教练
  3   我的局后复盘   读取最近一段真实建议记录
  4   策略笔记       直接阅读 28 篇离线案例
  5   安装检查       核对本机纯建议版和模组配置
  6   AI 教练配置   用记事本编辑本机接口与密钥
  0   退出菜单

游戏已启动时直接切回游戏。重新启动时选「玩 With Mods」，
确认 SpireInsight - Advice Only 1.2.2 后按 Play。
中文铁甲战士先显示建议，推演成功后补充两种起手的结果。F6 打开教练，点击输入框打字，点击发送或按 F5（可能计费）。F7 切换深入、简洁、解释。F8 显隐。
隐藏后仍在本地记录。退出模组版可停止记录。
"""


def run(python, module, *args):
    return subprocess.run([str(python), '-X', 'utf8', '-m', 'SpireInsight.' + module, *args],
                          cwd=ROOT).returncode == 0


def launch(choice):
    if choice in ('1', '5'):
        if not run(LIVE, 'steam_setup', 'check'):
            print('安装检查未通过。请查看 SpireInsight/LIVE.md，先不要加载模组。')
        elif choice == '1':
            os.startfile('steam://nav/games/details/646570')
        else:
            print('安装文件已核对。启动时请再次确认选中纯建议配置。')
    elif choice == '2':
        print('工作台运行时请保留此窗口。关闭服务可按 Ctrl+C。', flush=True)
        run(sys.executable, 'server', '--open')
    elif choice == '3':
        print('只读取本机真实记录。先生成摘要，分支推演最多等待三分钟。', flush=True)
        run(LIVE, 'steam_review', '--open')
    elif choice == '4':
        os.startfile(str(NOTES))
    elif choice == '6':
        from .coach_api import CONFIG
        CONFIG.parent.mkdir(exist_ok=True)
        if not CONFIG.exists():
            with CONFIG.open('xb') as f:
                f.write((ROOT/'SpireInsight'/'coach.example.json').read_bytes())
        print('填写 base_url、api_key 和 model，把 enabled 设为 true 后保存。请勿分享配置文件。')
        print('用菜单 2 打开对局复盘，选中节点后点「问 AI 教练」。')
        subprocess.Popen([str(Path(os.environ['SystemRoot'])/'System32'/'notepad.exe'),str(CONFIG)])
    else:
        print('请输入 0 到 6。')


def main():
    while True:
        print(MENU)
        choice = input('选择 > ').strip()
        if choice == '0':
            return
        try:
            launch(choice)
        except OSError as exc:
            print('无法打开本机组件。', exc)
        input('按回车返回菜单…')


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
