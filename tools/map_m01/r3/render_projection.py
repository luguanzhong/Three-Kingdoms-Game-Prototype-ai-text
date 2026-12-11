"""The stand-alone spherical LCC used by M0.1, in metres (x east, y north)."""
import math

RADIUS = 6371008.8
SOUTH_STD, NORTH_STD = map(math.radians, (25, 47))
N = math.log(math.cos(SOUTH_STD) / math.cos(NORTH_STD)) / math.log(
    math.tan(math.pi/4 + NORTH_STD/2) / math.tan(math.pi/4 + SOUTH_STD/2))
F = RADIUS * math.cos(SOUTH_STD) * math.tan(math.pi/4 + SOUTH_STD/2)**N / N
ORIGIN = F / math.tan(math.pi/4 + math.radians(36)/2)**N


def forward(lon, lat):
    rho = F / math.tan(math.pi/4 + math.radians(lat)/2)**N
    theta = N * math.radians(lon - 105)
    return rho * math.sin(theta), ORIGIN - rho * math.cos(theta)


def inverse(x, y):
    rho = math.hypot(x, ORIGIN-y)
    theta = math.atan2(x, ORIGIN-y)
    return 105 + math.degrees(theta/N), math.degrees(
        2*math.atan((F/rho)**(1/N))-math.pi/2)
