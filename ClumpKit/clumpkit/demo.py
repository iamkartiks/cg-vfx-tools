"""A hand-authored procedural bob for exercising every part of the tool offline."""
from math import cos, sin, pi
from .geometry import Card, Chain, mul, resample, fractions, mix


def sample(width=16.):
    cards, chains = [], []
    def lock(pts, normal, size, region, index):
        points = [mul(p, width) for p in pts]
        accent = (index % 5 == 1)
        colors = [(0.11, .09, .19), (.22, .18, .36), (.30, .27, .49),
                  (.32, .73, .72) if accent else (.56, .47, .76)]
        profile = [(.47+.53*sin(min(1., t*1.65)*pi*.5)) * (1.-.987*t**3.2)
                   for t in fractions(points)]
        widths = [size * width * f for f in profile]
        cards.append(Card(points, widths, [w*.53 for w in widths], normal,
                          "triangle" if region == 'fringe' else "square", colors))

    # Rounded shell, a shorter outer layer, then sweeping bangs.
    for layer, count in enumerate((23, 16)):
        for i in range(count):
            theta = 1.01 + (2*pi-2.02)*i/(count-1) + .05*layer
            path = []
            for j in range(17):
                u = j/16.
                a = .07+1.53*min(1., u/.55)
                drape = max(0., (u-.55)/.45)
                t = theta + .17*(1.-u)**2 - .09*sin(pi*u) + .08*drape*sin(3*theta)
                r = (.98+.115*layer+.04*sin(2*i))*sin(a) + .12*drape - .18*drape**4
                path.append((.53*r*sin(t)+.08*drape**3,
                             -.43+(.56+.056*layer)*cos(a)-drape*(.85+.13*sin(i*1.7)-.34*layer),
                             -.16+.58*r*cos(t)+.09*drape**3))
            lock(path, (cos(theta), 0., -sin(theta)), .235 if not layer else .21, "back", i+2*layer)
            if not layer and i % 3 == 1:
                chains.append(Chain(resample(cards[-1].points, 6), .36))
    for i in range(11):
        t = (i-5)/5.
        path = []
        for j in range(15):
            u = j/14.
            a = .15 + (1.45+.18*abs(t)**2+.13*sin(i*2.1))*u
            theta = t*1.04 + .35*(1-u) - .23*sin(u*pi)
            path.append((.57*sin(a)*sin(theta),
                         -.43+(.60+.02*cos(i*2))*cos(a)-.17*abs(t)**3*u**4,
                         -.15+(.59+.03*sin(2*i))*sin(a)*cos(theta)))
        lock(path, (cos(t), 0., -sin(t)), .172, "fringe", i+4)
        if i in (1, 5, 9):
            chains.append(Chain(resample(cards[-1].points, 4), .68))
    return cards, chains

