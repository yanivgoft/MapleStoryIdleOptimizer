"""Automatic horizontal DashFromMyself operations, mm and ms.
ManualDirection skills require a player choice. Ground variant assumed.
"""
DASHES = {
    13030: (3600, 300), 23020: (3600, 300), 33020: (3600, 300),
    72020: (-1000, 500), 82020: (-1000, 500),
    103020: (2500, 200), 113020: (2500, 200), 122040: (-1400, 400),
    163030: (2900, 300), 163031: (2900, 300), 164030: (1500, 300),
}

# ProjectileIndex -> forward, rear, spawn offset, forward mm/s, follows player.
# Horizontal projection of SkillProjectile + CreateProjectile.
AREAS = {
    53020: (2700, 2700, 0, 0, False),
    54040: (2700, 2700, 0, 0, False),  # fog child uses 53020
    64060: (6000, 6000, 0, 0, True),
    73030: (5000, 5000, 0, 0, True),
    93040: (4500, 4500, 0, 0, False),
    103040: (4500, 4500, 0, 0, False),
    114090: (1800, 1800, 2800, 0, False),
    154020: (3500, 3500, 900, 1200, False),
    154025: (2400, 1800, 1200, 0, False),
}
