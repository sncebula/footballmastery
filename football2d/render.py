"""Pygame viewer. Keys: SPACE pause, 1-5 speed (1x,2x,4x,8x,16x), D debug targets, ESC quit."""
import math
import pygame
from .config import *

HOME_C, AWAY_C, GK_C = (214, 54, 54), (60, 110, 220), (240, 200, 40)


class Viewer:
    def __init__(self, match, size=(1280, 800), speed=1.0):
        pygame.init()
        self.m = match
        self.screen = pygame.display.set_mode(size)
        pygame.display.set_caption('football2d match engine')
        self.font = pygame.font.SysFont(None, 22)
        self.big = pygame.font.SysFont(None, 34)
        self.W, self.H = size
        top = 60
        self.s = min((self.W - 60) / PITCH_L, (self.H - top - 40) / PITCH_W)
        self.ox = (self.W - PITCH_L * self.s) / 2
        self.oy = top + (self.H - top - PITCH_W * self.s) / 2
        self.speed = speed
        self.paused = False
        self.debug = False

    def P(self, x, y):
        return int(self.ox + x * self.s), int(self.oy + y * self.s)

    def pitch(self):
        sc, P = self.screen, self.P
        sc.fill((30, 120, 50))
        for i in range(0, 21):
            if i % 2 == 0:
                x0 = self.ox + i * PITCH_L / 21 * self.s
                pygame.draw.rect(sc, (34, 128, 54), (x0, self.oy, PITCH_L / 21 * self.s, PITCH_W * self.s))
        w = (255, 255, 255)
        pygame.draw.rect(sc, w, (*P(0, 0), PITCH_L * self.s, PITCH_W * self.s), 2)
        pygame.draw.line(sc, w, P(CX, 0), P(CX, PITCH_W), 2)
        pygame.draw.circle(sc, w, P(CX, CY), int(CIRCLE_R * self.s), 2)
        for gx, sgn in ((0, 1), (PITCH_L, -1)):
            pygame.draw.rect(sc, w, (*P(gx if sgn > 0 else gx - BOX_L, BOX_Y0), BOX_L * self.s, BOX_W * self.s), 2)
            pygame.draw.rect(sc, w, (*P(gx if sgn > 0 else gx - SIX_L, CY - 9.16), SIX_L * self.s, 18.32 * self.s), 2)
            pygame.draw.circle(sc, w, P(gx + sgn * PEN_SPOT, CY), 3)
            pygame.draw.rect(sc, (230, 230, 230), (*P(gx - (2 if sgn > 0 else 0), GOAL_Y0), 2 * self.s, GOAL_W * self.s), 0)

    def draw(self):
        m, sc, P = self.m, self.screen, self.P
        self.pitch()
        b = m.ball
        for t, col in ((m.home, HOME_C), (m.away, AWAY_C)):
            for p in t.on_pitch:
                c = GK_C if p.role == 'GK' else col
                pos = P(p.x, p.y)
                pygame.draw.circle(sc, (0, 0, 0), pos, int(0.95 * self.s) + 1)
                pygame.draw.circle(sc, c, pos, int(0.95 * self.s))
                if b.owner is p:
                    pygame.draw.circle(sc, (255, 255, 255), pos, int(1.3 * self.s), 2)
                pygame.draw.line(sc, (0, 0, 0), pos, (pos[0] + int(math.cos(p.facing) * 1.2 * self.s), pos[1] + int(math.sin(p.facing) * 1.2 * self.s)), 2)
                sc.blit(self.font.render(str(p.number), True, (255, 255, 255)), (pos[0] - 6, pos[1] - 7))
                bw = int(1.8 * self.s)
                pygame.draw.rect(sc, (60, 60, 60), (pos[0] - bw // 2, pos[1] + int(1.1 * self.s), bw, 3))
                pygame.draw.rect(sc, (120, 230, 120), (pos[0] - bw // 2, pos[1] + int(1.1 * self.s), int(bw * p.stamina), 3))
                if self.debug:
                    pygame.draw.line(sc, (255, 255, 0), pos, P(p.tx, p.ty), 1)
        gp = P(b.x, b.y)
        pygame.draw.circle(sc, (0, 0, 0), gp, 4)
        bp = (gp[0], gp[1] - int(b.z * self.s * 0.8))
        pygame.draw.circle(sc, (255, 255, 255), bp, 5)
        pygame.draw.circle(sc, (0, 0, 0), bp, 5, 1)
        pygame.draw.rect(sc, (20, 20, 30), (0, 0, self.W, 52))
        txt = f'{m.home.name}  {m.home.score} - {m.away.score}  {m.away.name}     {m.clock_str()}   [{m.state}]   x{self.speed:g}'
        sc.blit(self.big.render(txt, True, (255, 255, 255)), (20, 12))
        if m.events:
            c, k, tm, pl, tx = m.events[-1]
            sc.blit(self.font.render(f"{int(c // 60)}' {k} {tm} {pl} {tx}", True, (255, 220, 120)), (self.W - 420, 18))
        pygame.display.flip()

    def run(self):
        clock = pygame.time.Clock()
        acc = 0.0
        run = True
        while run and not self.m.finished:
            fdt = clock.tick(60) / 1000.0
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    run = False
                elif e.type == pygame.KEYDOWN:
                    if e.key == pygame.K_SPACE:
                        self.paused = not self.paused
                    elif e.key == pygame.K_d:
                        self.debug = not self.debug
                    elif pygame.K_1 <= e.key <= pygame.K_5:
                        self.speed = (1, 2, 4, 8, 16)[e.key - pygame.K_1]
            if not self.paused:
                acc += fdt * self.speed
                n = 0
                while acc >= DT and n < 40:
                    self.m.step()
                    acc -= DT
                    n += 1
                acc = min(acc, 0.5)
            self.draw()
        pygame.quit()
