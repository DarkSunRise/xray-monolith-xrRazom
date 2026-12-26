"""Provision isolated Squad3 instances on the same volume as a clean MT installation.

On Linux only --role online with --headless-only, from a packed simulation donor. The engine there is build/native-linux/portable.
"""
import argparse
import filecmp
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from travel.processes import CLIENT, LOAD, SERVER, WINDOWS

tools = Path(__file__).resolve().parent
repo = tools.parents[1]
output = repo/'_build/_game/bin_dbg/AnomalyDX11AVX.exe' if WINDOWS else repo.parent/'build/native-linux/portable/s3_sim'
# Installed per role below, never inherited from the donor.
own_scripts = {'modxml_xrr_test.script', *(path.name for path in tools.rglob('*.script'))}
immutable = {'.dds', '.ogf', '.omf', '.ogg', '.wav', '.thm', '.geom', '.geomx', '.cform', '.avi', '.ogm'}


def allow_pvp(app, allowed):
    path = app/'user.ltx'
    cfg = re.sub(rb'(?m)^xrr_friendly_fire [^\r\n]*\r?\n?', b'', path.read_bytes())
    path.write_bytes(cfg + f'xrr_friendly_fire {"on" if allowed else "off"}\r\n'.encode('ascii'))


def write_settings(base, app, server, qa, port, nick, max_players, interactive):
    cfg = (base/'appdata/user.ltx').read_bytes()
    settings = dict(xrr_player_name=nick, xrr_host_lan_port=port,
                    xrr_host_session='on' if server else 'off', xrr_host_steam='off',
                    xrr_max_players=max_players if server else 4,
                    xrr_skip_mod_check='off', xrr_allow_peer_save_load='off',
                    xrr_sync_teleport='off' if server else 'on', xrr_party_fast_travel='off' if server else 'on')
    if server or (qa and not interactive):
        settings.update(renderer='renderer_r4',rs_screenmode='windowed',vid_mode='1280x720',
            g_always_active='on',r_screenshot_mode='png',r3_msaa='st_opt_off',
            keypress_on_start='off',log_timestamps='1',snd_volume_eff='0',snd_volume_music='0',
            texture_lod=3,r__detail_radius=50,snd_cache_size=8,r__no_ram_textures='on',
            r__framelimit=40, xrr_voice_enable='off')
    for k, v in settings.items():
        cfg = re.sub(rb'(?m)^'+k.encode()+rb' [^\r\n]*\r?\n?',b'',cfg)
        cfg += f'\r\n{k} {v}\r\n'.encode('ascii')
    (app/'user.ltx').write_bytes(cfg)


def deploy_scripts(game, server, qa, interactive=False):
    scripts = game/'gamedata/scripts'
    shutil.copyfile(tools/'core/modxml_squad_server.script',scripts/'modxml_squad_server.script')
    for name in ('xrr_patch_pda.script', 'xrr_patch_quests.script',
                 'xrr_patch_companions.script', 'xrr_patch_meet.script'):  # changed since the installed release
        shutil.copyfile(repo/'xrRazom/gamedata/scripts'/name, scripts/name)
    # Newer than in GAMMA, see X44 in docs/engine/upstream-divergence.md.
    shutil.copyfile(repo/'gamedata/scripts/dxml_core.script', scripts/'dxml_core.script')
    if qa and not interactive:
        test = (tools.parent/'xrr_test/modxml_xrr_test.script').read_bytes()
        for hook, added in (
                (b'local function start_role()', b'if level.name()=="fake_start" then return end'),
                (b'out("character creation: Start with defaults")',
                 b'local faction = command_line():match("%-s3_faction%s+(%a+)")\n'
                 b'            if faction then self:OnFactionSelect(faction) end')):
            assert test.count(hook) == 1
            test = test.replace(hook, hook + b'\n    ' + added)
        (scripts/'modxml_xrr_test.script').write_bytes(test)
        for name in ('s3_qa.script', 'modxml_s3_qa_menu.script'):
            shutil.copyfile(tools/'test'/name, scripts/name)


def deploy(game, server, qa, interactive=False):
    """The files that change during development: executable and own scripts."""
    deploy_scripts(game, server, qa, interactive)
    exe = game/'bin'/(SERVER if server else CLIENT)
    if WINDOWS:
        shutil.copyfile(output,exe)
    else:
        exe.unlink(missing_ok=True)  # a server that still runs keeps its own
        for path in output.parent.glob('*.so*'):
            (exe.parent/path.name).unlink(missing_ok=True)
            shutil.copyfile(path,exe.parent/path.name)
        shutil.copy(output,exe)
        if server and (output.parent/LOAD).is_file():
            shutil.copy(output.parent/LOAD,exe.parent/LOAD)
    if server and not (game/'s3-headless-only.txt').exists():
        # Stock reference runs still use OpenAL. GAMMA asks for periods of 20 samples, and
        # OpenAL's mixer without a sound card then never sleeps.
        sound = game/'bin/alsoft.ini'
        sound.unlink(missing_ok=True)  # it may be a hard link to the donor's
        sound.write_text('[general]\nfrequency = 8000\nperiod_size = 800\nperiods = 3\nresampler = point\n', 'ascii')


def deploy_travel(game, server, play, name='gamma'):
    """The layers of the server with the adapter of one game, see ARCHITECTURE.md."""
    adapter = tools/'games'/name
    for layer in (tools/'core', tools/'anomaly', adapter):
        for path in layer.glob('*.script'):
            if server or not path.stem.endswith('_host'):
                shutil.copyfile(path, game/'gamedata/scripts'/path.name)
    for text in (tools/'text').glob('*/*.xml'):
        shutil.copyfile(text, game/'gamedata/configs/text'/text.parent.name/text.name)
    if server and (adapter/'configs').is_dir():
        shutil.copytree(adapter/'configs', game/'gamedata/configs', dirs_exist_ok=True)
    if (adapter/'setup.py').is_file():
        importlib.import_module(f'games.{name}.setup').setup(game, server, repo)
    if server and not play:
        shutil.copyfile(tools/'test/s3_test_host.script', game/'gamedata/scripts/s3_test_host.script')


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


def own_name(folder, name):
    """Windows does not tell a.ltx from A.ltx. On Linux every name is in small letters, so that ours replace the game's."""
    return folder/(name if WINDOWS else str(name).lower())


def mod_files(game):
    """Every file under gamedata by its name in small letters."""
    return {str((Path(folder)/name).relative_to(game)).lower(): Path(folder)/name
            for folder, _, names in os.walk(game/'gamedata') for name in names}


def follow_mods(base, game, headless_only):
    """An existing installation gets the mods of the game it was made from, after somebody has changed them there.

    A player whose mods differ from the server's is refused, so all have to come from one place.
    """
    if not base.follows:
        base.follows = mod_files(base.path)
        lines = sorted(f'{name} {(stat := path.stat()).st_size} {stat.st_mtime_ns}' for name, path in base.follows.items())
        base.stamp = hashlib.sha256('\n'.join(lines).encode()).hexdigest()
    marker = game/'s3-mods.txt'
    if marker.is_file() and marker.read_text('ascii') == base.stamp:
        return
    if headless_only:
        from headless_assets import keep
    mine, changed = mod_files(game), 0
    for name, src in base.follows.items():
        # The game writes the first two by itself.
        if src.name in ('axr_options.ltx', 'cache_dbg.ltx', 'xrrazom_lan_id.bin') or src.name in own_scripts or \
                headless_only and not keep(src.relative_to(base.path)):
            continue
        dst = mine.get(name)
        if dst and (os.path.samefile(src, dst) or filecmp.cmp(src, dst, False)):
            continue
        dst = dst or own_name(game, src.relative_to(base.path))
        dst.parent.mkdir(parents=True, exist_ok=True)
        part = dst.with_name(dst.name + '.s3new')
        part.unlink(missing_ok=True)
        (os.link if src.suffix.lower() in immutable else shutil.copyfile)(src, part)
        os.replace(part, dst)  # never into the old file, which may be a hard link
        changed += 1
    for name in mine.keys() - base.follows.keys():
        # These work by being there. What is ours comes back right after this.
        if mine[name].suffix == '.script' or mine[name].name.startswith('mod_') and mine[name].suffix == '.ltx':
            mine[name].unlink()
    marker.write_text(base.stamp, 'ascii')
    print('Mods', game, changed, 'files changed', flush=True)


class Mods:
    def __init__(self, path):
        self.path, self.follows, self.stamp = path, None, None


def install(base, dest, role, qa, port, nick, max_players, interactive=False, headless_only=False):
    if headless_only:
        from headless_assets import keep
    server = role == 'server'
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        game = Path(tmp)/'instance'
        for sub in ('bin','db','gamedata'):
            for folder, dirs, filenames in os.walk(base/sub):
                here = Path(folder)
                out = own_name(game, here.relative_to(base))
                out.mkdir(exist_ok=True,parents=True)
                for name in filenames:
                    src = here/name
                    if headless_only and not keep(src.relative_to(base)):
                        continue
                    if name in own_scripts or name == 'xrrazom_lan_id.bin':
                        continue
                    if sub == 'bin' and src.suffix.lower() not in (('.dll','.ini','.txt') if WINDOWS else ('.txt',)):
                        continue
                    if sub == 'db' or src.suffix.lower() in immutable:
                        os.link(src,own_name(out, name))
                    else:
                        shutil.copyfile(src,own_name(out, name))
        for name in (('fsgame.ltx',) if headless_only else ('fsgame.ltx','default-44100.mhr','default-48000.mhr')):
            shutil.copyfile(base/name,game/name)
        if headless_only:
            (game/'s3-headless-only.txt').write_text('NullRenderer only\n', 'ascii')
            if (base/'s3-media.txt').is_file():
                shutil.copyfile(base/'s3-media.txt',game/'s3-media.txt')
        app = game/'appdata'
        for sub in ('logs','savedgames','screenshots'):
            (app/sub).mkdir(parents=True)
        for src in (base/'appdata').glob('*.ltx'):
            if src.name.lower().startswith(('grading_', 'atmos_')):
                shutil.copyfile(src,own_name(app, src.name))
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


def deploy_server_qa(game):
    for name in ('s3_net_host.script', 's3_qa.script'):
        shutil.copyfile(tools/'test'/name, game/'gamedata/scripts'/name)


def game_of(root):
    """Which adapter a world runs, a folder of games."""
    name = json.loads((root/'world.json').read_text('utf-8')).get('game', 'gamma')
    if not (tools/'games'/name/'s3_game.script').is_file():
        raise SystemExit(f'world.json asks for a game that is not in games: {name}')
    return name


def redeploy(root, clients):
    """Put changes into a QA world whose maps are stopped. Clients that still run keep the build they have."""
    name = game_of(root)
    for game in root.glob('maps/*'):
        deploy(game, True, True, interactive=True)
        deploy_travel(game, True, play=True, name=name)
        deploy_server_qa(game)
    for game in root.glob('peer*/'):
        (deploy if clients else deploy_scripts)(game, False, True)
        deploy_travel(game, False, play=True, name=name)


def prepare_world(base, root, config, clients, headless_only=False):
    """An online world: one installation per map, and QA clients on request.

    Repeated calls only put the current build, mods and settings into what exists.
    Worlds, characters and identities stay.
    """
    root.mkdir(parents=True, exist_ok=True)
    if not (root/'world.json').exists():
        shutil.copyfile(config or tools/'travel/world.json', root/'world.json')
    world, name = json.loads((root/'world.json').read_text('utf-8')), game_of(root)
    if headless_only:
        from headless_assets import check_flags
        try:
            check_flags(world.get('server_flags', []), base, compact=True)
        except ValueError as error:
            raise SystemExit(str(error)) from error
    games = [(root/'maps'/one['level'], 'server', world['port'] + index, 'S3World')
             for index, one in enumerate(world['maps'])]
    games += [(root/f'peer{number}', f'peer{number}', world['port'], f'SquadQA{number}')
              for number in range(1, clients + 1)]
    for game, *_ in games:
        if game.exists() and (game/'s3-headless-only.txt').exists() != headless_only:
            raise SystemExit('Use a new directory to switch between full and simulation-only assets')
        if game.exists() and headless_only and ((base/'s3-packed-source.txt').is_file() !=
                                                (game/'db/s3/s3_001.db0').is_file()):
            raise SystemExit('Use a new directory to switch between loose and packed simulation media')
        if game.exists() and headless_only:
            src, dst = base/'s3-media.txt', game/'s3-media.txt'
            if src.is_file() != dst.is_file() or (src.is_file() and src.read_bytes() != dst.read_bytes()):
                raise SystemExit('Use a new directory to switch simulation media formats')
    mods = Mods(base)
    for game, role, port, nick in games:
        server = role == 'server'
        # An unattended client runs the test driver, and a map never does.
        if game.exists():
            if game.is_junction() or (game/'s3-instance.txt').read_text('ascii').split() != [role, 'online']:
                raise SystemExit(f'{game} is not a part of this world')
            with (game/'bin'/(SERVER if server else CLIENT)).open('r+b'):
                pass  # fails while that game runs
            follow_mods(mods, game, headless_only)
            deploy(game, server, True, interactive=server)
            write_settings(base, game/'appdata', server, True, port, nick, world['players'], False)
        else:
            install(base, game, role, True, port, nick, world['players'], interactive=server,
                    headless_only=headless_only)
        if server:
            allow_pvp(game/'appdata', world['pvp'])
        deploy_travel(game, server, play=True, name=name)
        if server and clients:
            deploy_server_qa(game)
        (game/'s3-instance.txt').write_text(f'{role}\nonline\n', 'ascii')
        print('Ready', game, flush=True)


def pack_player(dest, address):
    """What a player adds to an installed Squad3: our build, scripts, texts and an installer."""
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(tools/'player', dest, ignore=shutil.ignore_patterns('Play.*'))
    files = dest/'files'
    for folder in ('bin', 'gamedata/scripts', *(f'gamedata/configs/text/{one.name}' for one in (tools/'text').iterdir())):
        (files/folder).mkdir(parents=True)
    deploy(files, False, False)
    deploy_travel(files, False, True)
    # The compiler leaves the folder of this checkout in assert texts. Same length, so nothing moves.
    exe = files/'bin/AnomalyDX11AVX.exe'
    exe.write_bytes(re.sub(re.escape(str(repo).encode()), lambda found: b'_'*len(found[0]), exe.read_bytes(), flags=re.I))
    for name in ('Play.cmd', 'Play.ps1'):
        shutil.copyfile(tools/'player'/name, files/name)
    if address:
        (dest/'server.txt').write_text(address + '\n', 'ascii')
    print('Packed', shutil.make_archive(str(dest), 'zip', dest.parent, dest.name), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('game', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--role', choices=['server','client','test','load','travel','online','player'], required=True)
    parser.add_argument('--world', type=Path, help='Settings for a new --role online, by default travel/world.json')
    parser.add_argument('--clients', type=int, default=0, help='Unattended clients for tests of --role online')
    parser.add_argument('--headless-only', action='store_true',
                        help='Omit visual assets for new online maps and headless-only QA clients')
    parser.add_argument('--address', help='The server for --role player: ADDRESS or ADDRESS:PORT. The launcher asks for it and needs none')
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
    if a.headless_only and a.role != 'online':
        parser.error('--headless-only requires --role online')
    base, root = a.game.resolve(strict=True), a.dest.resolve()
    if not 1 <= a.max_players <= 100 or (a.role == 'client' and a.max_players != 4):
        parser.error('Use --max-players 1..100 only on a server or test group')
    if a.combat_qa and a.role not in ('test', 'load'):
        parser.error('--combat-qa requires --role load or test')
    if a.play and a.role != 'travel':
        parser.error('--play requires --role travel')
    if not (base/'db/files.db0').is_file() or not (base/'gamedata/scripts/zcc_casual_coop.script').is_file():
        parser.error('Use the Game folder of an installed Squad3 MT beta 2')
    if (base/'s3-packed-source.txt').is_file() and not a.headless_only:
        parser.error('A packed simulation donor requires --headless-only')
    if not WINDOWS and not (a.role == 'online' and a.headless_only):
        parser.error('Linux runs only --role online --headless-only')
    if not 1024 <= a.port <= 65535 or not re.fullmatch(r'([A-Za-z]:[\\/]|/)[A-Za-z0-9._\\/,-]+',str(root)):
        parser.error('Use a short absolute destination without spaces and a valid port')
    if base.drive != root.drive or root.is_relative_to(base) or base.is_relative_to(root):
        parser.error('Use a separate directory on the same volume')
    if a.role == 'client' and not re.fullmatch('[a-zA-Z0-9_]{1,20}',a.nick or ''):
        parser.error('Pass a unique --nick for this client')
    if a.role == 'player':
        if not re.fullmatch(r'[A-Za-z0-9.-]+(:\d+)?', a.address or 'none') or not root.name.startswith('Squad3-Online'):
            parser.error('Pass a destination called Squad3-Online... and a valid --address')
        pack_player(root, a.address)
    elif a.role == 'online':
        prepare_world(base, root, a.world, a.clients, a.headless_only)
    elif a.role == 'travel':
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
                deploy_travel(root/folder, role == 'server', a.play)
            previous = root/'previous-sync'
            if previous.exists():
                shutil.rmtree(previous)
            if (root/'sync').exists():
                (root/'sync').rename(previous)
            sys.exit()
        for folder, role, nick in roles:
            install(base, root/folder, role, True, a.port + (folder == 'garbage'), nick, a.max_players,
                    interactive=a.play and role == 'peer1')
            deploy_travel(root/folder, role == 'server', a.play)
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
