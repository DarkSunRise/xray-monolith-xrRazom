"""Provision isolated Squad3 instances on the same NTFS volume as a clean MT installation."""
import argparse
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

tools = Path(__file__).resolve().parent
repo = tools.parents[1]
output = repo/'_build/_game/bin_dbg/AnomalyDX11AVX.exe'
# Installed per role below, never inherited from the donor.
own_scripts = {'modxml_squad_server.script', 'modxml_xrr_test.script', 'modxml_s3_combat.script',
               'modxml_s3_travel.script', 's3_travel_host.script', 's3_routes.script',
               'modxml_s3_squad.script', 's3_squad_host.script',
               'modxml_s3_quest.script', 's3_quest_host.script'}
immutable = {'.dds', '.ogf', '.omf', '.ogg', '.wav', '.thm', '.geom', '.geomx', '.cform', '.avi', '.ogm'}


def write_settings(base, app, server, qa, port, nick, max_players, interactive):
    cfg = (base/'appdata/user.ltx').read_bytes()
    settings = dict(xrr_player_name=nick, xrr_host_lan_port=port,
                    xrr_host_session='on' if server else 'off', xrr_host_steam='off',
                    xrr_max_players=max_players if server else 4,
                    xrr_skip_mod_check='off', xrr_allow_peer_save_load='off')
    if server or (qa and not interactive):
        settings.update(renderer='renderer_r4',rs_screenmode='windowed',vid_mode='1280x720',
            g_always_active='on',r_screenshot_mode='png',r3_msaa='st_opt_off',
            keypress_on_start='off',log_timestamps='1',snd_volume_eff='0',snd_volume_music='0',
            texture_lod=3,r__detail_radius=50,snd_cache_size=64,r__no_ram_textures='on',
            r__framelimit=40, xrr_voice_enable='off')
    for k, v in settings.items():
        cfg = re.sub(rb'(?m)^'+k.encode()+rb' [^\r\n]*\r?\n?',b'',cfg)
        cfg += f'\r\n{k} {v}\r\n'.encode('ascii')
    (app/'user.ltx').write_bytes(cfg)


def deploy(game, server, qa, interactive=False):
    """The files that change during development: executable and own scripts."""
    scripts = game/'gamedata/scripts'
    shutil.copyfile(tools/'modxml_squad_server.script',scripts/'modxml_squad_server.script')
    shutil.copyfile(repo/'xrRazom/gamedata/scripts/xrr_patch_pda.script',scripts/'xrr_patch_pda.script')
    if qa and not interactive:
        test = (tools.parent/'xrr_test/modxml_xrr_test.script').read_bytes()
        hook = b'local function start_role()'
        assert test.count(hook) == 1
        (scripts/'modxml_xrr_test.script').write_bytes(test.replace(
            hook,hook+b'\n    if level.name()=="fake_start" then return end'))
    exe = 'Squad3Server.exe' if server else 'AnomalyDX11AVX.exe'
    shutil.copyfile(output,game/'bin'/exe)


def deploy_travel(game, server):
    half = (('s3_travel_host.script', 's3_squad_host.script', 's3_quest_host.script') if server else
            ('modxml_s3_travel.script', 'modxml_s3_squad.script', 'modxml_s3_quest.script'))
    for name in ('s3_routes.script', *half):
        shutil.copyfile(tools/name, game/'gamedata/scripts'/name)
    for text in (tools/'text').glob('*/*.xml'):
        shutil.copyfile(text, game/'gamedata/configs/text'/text.parent.name/text.name)


def refresh(base, game, server, port, nick, max_players, interactive):
    """Return an installation of the travel lab to its first start, with the current build.

    Keeps the game files, the shader cache and the LAN identity. Logs of the
    last run stay in "previous" until the next refresh.
    """
    marker, app, old = game/'s3-instance.txt', game/'appdata', game/'previous'
    installed = marker.stat().st_mtime
    for folder, _, _ in os.walk(game/'gamedata'):
        for entry in os.scandir(folder):
            # Settings that the game wrote. Linked media are never touched.
            if not entry.is_file() or entry.stat().st_mtime <= installed + 1:
                continue
            path = Path(entry.path)
            if path.suffix.lower() in immutable:
                continue
            source = base/path.relative_to(game)
            path.unlink()
            if source.exists():
                shutil.copyfile(source, path)
                os.utime(path, (installed, installed))
    deploy(game, server, True, interactive)
    deploy_travel(game, server)
    if old.exists():
        shutil.rmtree(old)
    old.mkdir()
    for sub in ('logs', 'savedgames', 'screenshots'):
        (app/sub).rename(old/sub)
        (app/sub).mkdir()
    for path in app.glob('s3-*.txt'):
        path.rename(old/path.name)
    write_settings(base, app, server, True, port, nick, max_players, interactive)
    print('Refreshed', game, flush=True)


def install(base, dest, role, qa, port, nick, max_players, interactive=False):
    server = role == 'server'
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        game = Path(tmp)/'instance'
        for sub in ('bin','db','gamedata'):
            for folder, dirs, filenames in os.walk(base/sub):
                here = Path(folder)
                out = game/here.relative_to(base)
                out.mkdir(exist_ok=True,parents=True)
                for name in filenames:
                    src = here/name
                    if name in own_scripts or name == 'xrrazom_lan_id.bin':
                        continue
                    if sub == 'bin' and src.suffix.lower() not in ('.dll','.ini','.txt'):
                        continue
                    if sub == 'db' or src.suffix.lower() in immutable:
                        os.link(src,out/name)
                    else:
                        shutil.copyfile(src,out/name)
        for name in ('fsgame.ltx','default-44100.mhr','default-48000.mhr'):
            shutil.copyfile(base/name,game/name)
        app = game/'appdata'
        for sub in ('logs','savedgames','screenshots'):
            (app/sub).mkdir(parents=True)
        for src in (base/'appdata').glob('*.ltx'):
            if src.name.lower().startswith(('grading_', 'atmos_')):
                shutil.copyfile(src,app/src.name)
        write_settings(base, app, server, qa, port, nick, max_players, interactive)
        deploy(game, server, qa, interactive)
        (game/'s3-instance.txt').write_text(role+'\n'+('qa' if qa else 'normal')+'\n','ascii')
        if not qa:
            if server:
                shutil.copyfile(tools/'World.ps1',game/'World.ps1')
                for action in ('Start','Save','Stop','Status'):
                    (game/(action+'.cmd')).write_text(
                        '@echo off\ncd /d "%~dp0" || exit /b 1\n'
                        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\\World.ps1" '
                        f'-Root . -Action {action.lower()}\n'
                        + ('if errorlevel 1 pause\n' if action == 'Start' else 'pause\n'), 'ascii')
            else:
                (game/'Play.cmd').write_text(
                    '@echo off\ncd /d "%~dp0bin" || exit /b 1\n'
                    'start "Squad3" "AnomalyDX11AVX.exe" -nointro\n','ascii')
        game.rename(dest)
        print('Provisioned',dest,flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--role', choices=['server','client','test','load','travel'], required=True)
    parser.add_argument('--port', type=int, default=28751)
    parser.add_argument('--max-players', type=int, default=4,
                        help='Server only. Experimental above 4, absolute maximum 100.')
    parser.add_argument('--combat-qa', action='store_true',
                        help='Enable combat on a disposable --role load (one full client) or test (two)')
    parser.add_argument('--play', action='store_true', help='Travel lab with a single interactive client')
    parser.add_argument('--refresh', action='store_true',
                        help='Reset an existing --role travel lab and put the current build into it')
    parser.add_argument('--nick')
    a = parser.parse_args()
    base, root = a.game.resolve(strict=True), a.dest.resolve()
    if not 1 <= a.max_players <= 100 or (a.role == 'client' and a.max_players != 4):
        parser.error('Use --max-players 1..100 only on a server or test group')
    if a.combat_qa and a.role not in ('test', 'load'):
        parser.error('--combat-qa requires --role load or test')
    if a.play and a.role != 'travel':
        parser.error('--play requires --role travel')
    if not (base/'db/files.db0').is_file() or not (base/'gamedata/scripts/zcc_casual_coop.script').is_file():
        parser.error('Use the Game folder of an installed Squad3 MT beta 2')
    if not 1024 <= a.port <= 65535 or not re.fullmatch(r'[A-Za-z]:[\\/][A-Za-z0-9._\\/,-]+',str(root)):
        parser.error('Use a short absolute destination without spaces and a valid port')
    if base.drive != root.drive or root.is_relative_to(base) or base.is_relative_to(root):
        parser.error('Use a separate directory on the same volume')
    if a.role == 'client' and not re.fullmatch('[a-zA-Z0-9_]{1,20}',a.nick or ''):
        parser.error('Pass a unique --nick for this client')
    if a.role == 'travel':
        if root.exists() != a.refresh or a.port == 65535 or a.max_players < 2:
            parser.error('Travel requires an unused QA root (or an existing one with --refresh), two consecutive ports and two slots')
        roles = [('cordon','server','S3Cordon'), ('garbage','server','S3Garbage'),
                 ('peer1','peer1','SquadQA1')]
        if not a.play:
            roles.append(('peer2','peer2','SquadQA2'))
        if a.refresh:
            expected = {root/folder for folder, _, _ in roles}
            for game in expected:
                marker = game/'s3-instance.txt'
                if game.is_junction() or not marker.is_file() or marker.read_text('ascii').split()[1:] != ['qa', 'travel']:
                    parser.error('Not a complete travel lab of the same kind')
            if a.play and (root/'peer2').exists():
                parser.error('This lab was prepared for two automated clients')
            for folder, role, _ in roles:
                # Opening it for writing fails while that game runs.
                with (root/folder/'bin'/('Squad3Server.exe' if role == 'server' else 'AnomalyDX11AVX.exe')).open('r+b'):
                    pass
            for folder, role, nick in roles:
                refresh(base, root/folder, role == 'server', a.port + (folder == 'garbage'), nick, a.max_players,
                        a.play and role == 'peer1')
            previous = root/'previous-sync'
            if previous.exists():
                shutil.rmtree(previous)
            if (root/'sync').exists():
                (root/'sync').rename(previous)
            sys.exit()
        for folder, role, nick in roles:
            install(base, root/folder, role, True, a.port + (folder == 'garbage'), nick, a.max_players,
                    interactive=a.play and role == 'peer1')
            deploy_travel(root/folder, role == 'server')
            (root/folder/'s3-instance.txt').write_text(f'{role}\nqa\ntravel\n','ascii')
    elif a.role in ('test','load'):
        roles = [('server','S3Server'),('peer1','SquadQA1')]
        if a.role == 'test':
            roles.append(('peer2','SquadQA2'))
        for role,nick in roles:
            install(base, root/role, role, True, a.port, nick, a.max_players)
            if a.combat_qa:
                shutil.copyfile(tools/'load/modxml_s3_combat.script',
                                root/role/'gamedata/scripts/modxml_s3_combat.script')
        if a.role == 'load' or a.combat_qa:
            with (root/'server/appdata/user.ltx').open('ab') as cfg:
                cfg.write(b'\r\nxrr_rpc_stats 1\r\nxrr_perf_probe 1\r\n')
    else:
        install(base, root, a.role, False, a.port, 'S3Server' if a.role == 'server' else a.nick, a.max_players)
