"""What the installation of «Рейд во Мрак» needs before our engine can run it."""
import re
import shutil

SHADERS = 'gamedata/shaders/r3'


def setup(game, server, repo):
    # The visible body of the player is a creature of its own. A server cannot run it, and a
    # client that has it asks for one.
    (game/'gamedata/scripts/swm_legs.script').unlink(missing_ok=True)
    # The engine is newer than the mod and hands grass over in another format, as in GAMMA.
    path = game/SHADERS/'common_iostructs.h'
    text = path.read_text('latin-1')
    if 'float2 tc : TEXCOORD0;\n#else' not in text:
        text, count = re.subn(r'(struct\s+v_detail\s*\{[^}]*?)(int4\s+misc\s*:\s*TEXCOORD0;[^\n]*)',
                              r'\1\n#ifdef USE_DX11\n\tfloat2 tc : TEXCOORD0;\n#else\n\t\2\n#endif', text)
        assert count == 1, path
        path.write_text(text, 'latin-1')
    shutil.copyfile(repo/'gamedata/shaders/r3/deffer_detail_s_flat.vs', game/SHADERS/'deffer_detail_s_flat.vs')
    shutil.copyfile(game/SHADERS/'deffer_detail_w_flat.vs', game/SHADERS/'deffer_grass.vs')
