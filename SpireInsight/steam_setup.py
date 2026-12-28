"""Build an observation-only Steam Advisor in private/. Never starts a run."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import importlib.util

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'private'
SRC=PRIVATE/'steam-advisor-1.1.0'
DEST=PRIVATE/'steam-passive'
MOD='ApotheosisSteam.jar'
PROFILE='SpireInsight - Advice Only'
PIN={
    'build.py':'bdd7db2797d3b548e8c0cac04f9ae5087ca315a8685e45d65803c32404c01663',
    'install.py':'08b8d03aba4263ceec42c3131484e88efe6021200ba2530ff670ef7e95fd7928',
    'live.py':'f6cfb0ba45041f957bea206721550931896ebe263d80d492a101e3ef99e1cf60',
    'SteamSupport.java':'d0c16979c477ee5e776cc48a4d23728ef91729b93aae6d3b1862ddb82a47823e'}
ECJ='ac0ba5876eaf7ebb47749a0d1be179c51f194b9dd0b875d1c09e1b530f5a2db5'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def upstream(name):
    path=SRC/'steam-advisor'/name
    require(sha(path)==PIN[name],f'Unexpected Steam Advisor release file {name}')
    return path.read_text('utf8')


def replace(text,old,new):
    require(text.count(old)==1,'Unexpected source near '+old[:40])
    return text.replace(old,new)


def support(text):
    text=replace(text,'static boolean show = true;', '''static boolean show = true;
    static int detail = 1;
    static String panelTitle() {
        if (!zh()) return "Advice only   F8";
        return "F6 教练   F7 " + (detail==0 ? "简洁" : detail==1 ? "解释" : "深入") + "   F8 显隐";
    }
    static boolean showLine(HudOverlay.Line line) {
        if (line.texts.isEmpty()) return true;
        String tag=line.texts.get(0);
        if (tag.equals("依据  ") || tag.equals("取舍  ")) return detail>=1;
        if (tag.equals("对比  ") || tag.equals("试算  ")) return detail>=2;
        return true;
    }''')
    text=replace(text,'if (Gdx.input.isKeyJustPressed(Input.Keys.F8)) {',
        '''if (zh() && Gdx.input.isKeyJustPressed(Input.Keys.F7)) {
            detail=(detail+1)%3;
        }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F8)) {''')
    text=replace(text,'else if (cmd.length()<150) toGame.put(cmd);',
        'else if (cmd.startsWith("@coach ")) CoachPanel.receive(cmd); else if (cmd.length()<150) toGame.put(cmd);')
    text=text.replace('Advisor.clearRun(); HudOverlay.clearRun();',
                      'Advisor.clearRun(); HudOverlay.clearRun(); CoachPanel.reset();')
    text=replace(text,'        watch();\n        if (!hasGame()) return;', '        watch();\n        if (!hasGame()) {CoachPanel.detach(); return;}')
    text=replace(text,'    static void hotkeys() {','''    static boolean askCoach(String line) {
        return ready && !exiting && line.startsWith("@coach ") && line.length()<5000
            && line.indexOf(10)<0 && line.indexOf(13)<0 && toAgent.offer(line);
    }
    static void hotkeys() {''')
    start=text.index('        if (!show) return;',text.index('static void hotkeys()'))
    end=text.index('    static void forward(',start)
    text=text[:start]+'        CoachPanel.hotkeys();\n        Advisor.autoplay=false;\n    }\n'+text[end:]
    start=text.index('        // Never start, load')
    end=text.index('    @SpirePatch',start)
    text=text[:start]+'        note("Blocked non-observation command");\n    }\n'+text[end:]
    require(text.count('CommunicationMod.queueCommand(')==1 and
            'if(cmd.equals("state") || cmd.matches("wait [0-9]{1,4}")) {\n            CommunicationMod.queueCommand(cmd);return;' in text,
            'Unsafe Java command gate')
    return text[:text.index('    // The Workshop enabler')]+'''    static String communicationModVersion() {
        com.evacipated.cardcrawl.modthespire.ModInfo[] mods = com.evacipated.cardcrawl.modthespire.Loader.MODINFOS;
        if(mods!=null) for(com.evacipated.cardcrawl.modthespire.ModInfo mod:mods)
            if("CommunicationMod".equals(mod.ID)) return String.valueOf(mod.ModVersion);
        return null;
    }
}
'''


def builder(text):
    text=replace(text,'version="1.1.0",','version="1.2.2",')
    text=replace(text,"if path.name=='PortalGatePatch.java':continue",
                 "if path.name in ('PortalGatePatch.java','ContinuePress.java','RewardCancelPatch.java','SurroundedFacingPatch.java'):continue")
    text=replace(text,"if not javac or not Path(javac).is_file():","if not (root.parent/'ecj.jar').is_file():")
    text=replace(text,"[str(javac),'-proc:none'",'''[config["java"],"-jar",str(root.parent/"ecj.jar"),"-nowarn","-proc:none"''')
    text=replace(text,'name="Apotheosis - Steam Advisor"','name="SpireInsight - Advice Only"')
    text=replace(text,'description="Advice & autoplay'+text.split('description="Advice & autoplay')[1].split('",')[0]+'"',
                 'description="Player input only. F6 opens the optional AI coach. F7 cycles Chinese explanations. F8 toggles advice."')
    text=replace(text,"here/'SteamSupport.java']","here/'SteamSupport.java',here/'CoachPanel.java',here/'CoachInput.java']")
    insert='''    if name=="HudOverlay.java":
        text=replace(text,"      broken = true;","      CoachPanel.detach(); broken = true;")
        text=replace(text,"latestW == null && advLines == null)", "latestW == null && advLines == null && !CoachPanel.visible())")
        text=replace(text,"wAge > HIDE_NANOS && advLines == null)", "wAge > HIDE_NANOS && advLines == null && !CoachPanel.visible())")
        marker="  }\\n\\n  /**\\n   * A text panel's steady width"
        text=replace(text,marker,"    if (CoachPanel.visible()) CoachPanel.render(sb, header, text);\\n"+marker)
    if name=="RngStatePatch.java":
        text=replace(text,"SurroundedFacingPatch.communicationModVersion()", "SteamSupport.communicationModVersion()")
    if name=="Advisor.java":
        text=replace(text,'public static volatile boolean autoplay = !"off".equalsIgnoreCase(System.getProperty(AUTOPLAY_PROPERTY, "on"));','public static volatile boolean autoplay = false;')
        lines=[]
        for line in text.splitlines():
            if "title.texts.add(" in line and "F9 Step" in line:
                line='      title.texts.add(SteamSupport.panelTitle());'
            elif "title.texts.add(" in line and ("F10 Auto" in line or "F11 Delay" in line):
                continue
            lines.append(line)
        text="\\n".join(lines)
        text=replace(text,"out.addAll(p.lines);","for (HudOverlay.Line row : p.lines) if (SteamSupport.showLine(row)) out.add(row);")
        if "autoplay = !" in text or 'F9 Step' in text: raise ValueError("unexpected hotkey")
'''
    return replace(text,'    return text\n\ndef build()',insert+'    return text\n\ndef build()')


def worker(text):
    for expr,indent in [('self.last',8),('m',12)]:
        spaces=' '*indent
        text=replace(text,spaces+'if automatic('+expr+'):\n'+spaces+'    return super().send(command)\n','')
    text=text.replace(' F9 authorizes exactly one input.', ' No command can be submitted on behalf of the player.')
    for payload in ('"ready"','"@finished "+str(ident[0])','"@manual"'):
        text=replace(text,'print('+payload+',flush=True)','game_coach.write('+payload+')')
    return replace(text,'    main()\n','''    sys.path.insert(0, str(BASE.parent.parent))
    from SpireInsight import passive, capture_steam, journal, live_explain, game_coach
    passive.install()
    from SpireInsight.steam_setup import verify_files
    check_only = sys.argv[1:] == ["--check-only"]
    verify_files(installed=not check_only)
    live_explain.install(advisor.Advisor)
    capture_steam.attach(BASE, HERE/"captures", source_manifest=HERE/"manifest.json")
    journal.attach(BASE, HERE/"records", source_kind="steam-game")
    if not getattr(agent.run_shadow, "_spireinsight_journal", False):
        raise RuntimeError("Journal not attached")
    if check_only:
        from sts_env import _native
        print("passive guard ready; F7 explanations ready; F6 coach ready", flush=True)
        sys.exit(0)
    game_coach.install(Live,advisor.Advisor)
    main()
''')


def paths():
    return {k:Path(v) for k,v in json.loads((DEST/'game.json').read_text('utf-8-sig')).items()}


def agent_source():
    path=SRC/'python/sts_bridge/agent.py'
    require(sha(path)=='acb8ddd3f017a2134dde967f95910217c8e79e2553c28b3da417e134ab02d30e','Unexpected agent')
    return replace(path.read_text('utf8'),'                    adv.played(a, x, label if n == 0 else None)',
                   '                    adv._spire_inference = dict(matches=[f[2] for f in found], merged=len(steps_)>1, position=n)\n'
                   '                    adv.played(a, x, label if n == 0 else None)')


def manifest(config):
    result={}
    for k,p in dict(game=config['game_jar'],modthespire=config['modthespire'],
                    basemod=config['basemod'],communicationmod=config['communicationmod'],
                    advisor_jar=DEST/'mod'/MOD).items():
        with zipfile.ZipFile(p) as z:
            if k=='game':
                require(sha(p)=='cfad868ac8d65a88e71a0bf096fb09f78811e553effe0787c5309a655e081673','Game version changed')
                version='V2.3.4 (12-18-2022)'
            elif k=='modthespire':
                props=z.read('META-INF/MANIFEST.MF').decode()
                version=next((x.split(': ',1)[1] for x in props.splitlines() if x.startswith('Implementation-Version: ')),None)
                if not version:
                    version=re.search(r'(?m)^version\s*=\s*(\S+)',z.read('META-INF/version.prop').decode()).group(1)
            else:
                info=json.loads(z.read('ModTheSpire.json'))
                version=info['version']
                if k=='advisor_jar':
                    require(info['name']==PROFILE,'Wrong Advisor build')
                    require(sha(p)=='2bee69957e060ac7f71c27ec5aa74674ead100d772705a1e54d7ee8acf48099b',
                            'Unreviewed Java artifact. Check the build before installing.')
                    require(not any(any(tag in n for tag in ('ContinuePress','RewardCancelPatch','PortalGatePatch',
                                'SurroundedFacingPatch','StandardRuns','StandardLuckyDay')) for n in z.namelist()),'Unexpected game control patch')
                    code=z.read('selfsts/bridge/SteamSupport.class')
                    require(info['version']=='1.2.2' and b'CoachPanel' in code and
                            b'CoachPanel' in z.read('selfsts/bridge/HudOverlay.class') and
                            b'askCoach' in z.read('selfsts/bridge/CoachPanel.class') and
                            b'CoachInput' in z.read('selfsts/bridge/CoachPanel.class') and
                            b'ImmGetCompositionStringW' in z.read('selfsts/bridge/CoachInput.class'),'Missing coach')
                    require(b'showLine' in code and b'panelTitle' in code and
                            b'Blocked non-observation command' in code and b'singleStep' not in code and
                            b'toggle' not in code and b'click Left' not in code,'Wrong Java input gate')
                    version+='-passive'
            result[k]=dict(version=version,sha256=sha(p))
    return result


def prepare():
    require(sha(PRIVATE/'ecj.jar')==ECJ,'Unexpected compiler')
    if not (DEST/'ready.txt').is_file():
        DEST.mkdir(exist_ok=True)
        for name in ('steam-advisor','python','mod','java','models','data'):
            shutil.copytree(SRC/name,DEST/name,dirs_exist_ok=True)
        for name in ('LICENSE','setup_game.py'):
            shutil.copy2(SRC/name,DEST/name)
        subprocess.run([sys.executable,'-m','venv','--without-pip',DEST/'.venv'],check=True)
        target=DEST/'.venv/Lib/site-packages'
        for p in [*(ROOT/'.venv/Lib/site-packages').glob('numpy*'),*(PRIVATE/'steam-runtime').glob('*')]:
            shutil.copytree(p,target/p.name,dirs_exist_ok=True)
        (DEST/'ready.txt').write_text('Steam 1.1.0 private runtime initialized')
    home=DEST/'steam-advisor'
    python=DEST/'.venv/Scripts/python.exe'
    subprocess.run([python,'-I',DEST/'setup_game.py'],check=True)
    (DEST/'python/sts_bridge/agent.py').write_text(agent_source(),encoding='utf8',newline='\n')
    for source in ('CoachPanel.java','CoachInput.java'):
        shutil.copyfile(ROOT/'SpireInsight'/source,home/source)
    for name,adapt in [('SteamSupport.java',support),('build.py',builder),('live.py',worker)]:
        (home/name).write_text(adapt(upstream(name)),encoding='utf8',newline='\n')
    subprocess.run([python,'-I',home/'build.py'],check=True)
    inventory=manifest(paths())
    (home/'manifest.json').write_text(json.dumps(inventory,indent=2),encoding='utf8')
    print(inventory)


def verify_files(installed=True):
    config=paths()
    home=DEST/'steam-advisor'
    require((home/'live.py').read_text('utf8')==worker(upstream('live.py')),'Worker changed')
    require((DEST/'python/sts_bridge/agent.py').read_text('utf8')==agent_source(),'Worker agent changed')
    require(sha(DEST/'models/pi3c10/agent.npz')=='c2013b6a9f78f9ae303b4f5d781064c20a7915caa0cbe88c8f6d22eff7f91a65',
            'Unexpected policy weights')
    require(sha(DEST/'.venv/Lib/site-packages/sts_env/_native.pyd')=='6db4a989d090f042c46e75180fda09e772b14f6c6804e5200298e69b803b589f',
            'Unexpected simulator')
    inventory=json.loads((home/'manifest.json').read_text('utf8'))
    require(inventory==manifest(config),'Source files changed. Recheck the installed profile.')
    if not installed:
        return
    for name,key in [('CommunicationMod.jar','communicationmod'),('BaseMod.jar','basemod'),(MOD,'advisor_jar')]:
        require(sha(config['game_jar'].parent/'mods'/name)==inventory[key]['sha256'],'Installed mod changed: '+name)


def installer():
    path=DEST/'steam-advisor/install.py'
    require(sha(path)==PIN['install.py'],'Unknown installer')
    spec=importlib.util.spec_from_file_location('install',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.PROFILE=PROFILE
    return module


def deploy(mode):
    from sts_env._native import canonical_fields_json
    from importlib.metadata import version
    require(version('self-sts-engine')=='1.6.0+steam.1','Use private/steam-passive/.venv/Scripts/python.exe')
    api=installer()
    config=paths()
    home=DEST/'steam-advisor'
    game=config['game_jar'].parent
    marker=game.parents[1]/'appmanifest_646570.acf'
    require(re.search(r'"appid"\s+"646570"',marker.read_text()) and game.name=='SlayTheSpire','Not Steam 646570')
    sources={n:config[k] for n,k in [('BaseMod.jar','basemod'),('CommunicationMod.jar','communicationmod')]}
    sources[MOD]=DEST/'mod'/MOD
    fields=canonical_fields_json()[0].encode()
    if mode=='stage':
        with tempfile.TemporaryDirectory(dir=PRIVATE) as d:
            temporary=Path(d)/'runtime'
            (temporary/'mod').mkdir(parents=True)
            shutil.copy2(sources[MOD],temporary/'mod'/MOD)
            test=api.Install(temporary,Path(d)/'game',Path(d)/'config')
            test.install(sources,fields)
            test.check()
            test.undo(False)
        return
    target=api.Install(DEST,game,Path(os.environ['LOCALAPPDATA'])/'ModTheSpire')
    if mode in ('preview','undo'):
        target.undo(mode=='preview')
        return
    require(json.loads((home/'manifest.json').read_text())==manifest(config),'Build changed')
    require((home/'live.py').read_text('utf8')==worker(upstream('live.py')),'Unexpected worker')
    subprocess.run([sys.executable,'-I','-X','utf8',home/'live.py','--check-only'],check=True)
    if mode=='upgrade':
        target.upgrade(fields)
    elif mode=='install':
        target.install(sources,fields)
    target.check()
    verify_files()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','stage','install','upgrade','check','preview','undo'])
    mode=parser.parse_args().mode
    if mode=='prepare':
        prepare()
    else:
        deploy(mode)
