"""Constants. Units: metres, seconds.  x = pitch length (0..105), y = pitch width (0..68)."""
PITCH_L = 105.0
PITCH_W = 68.0
CX = PITCH_L / 2.0
CY = PITCH_W / 2.0
GOAL_W = 7.32
GOAL_H = 2.44
GOAL_Y0 = CY - GOAL_W / 2.0
GOAL_Y1 = CY + GOAL_W / 2.0
BOX_L = 16.5
BOX_W = 40.32
BOX_Y0 = CY - BOX_W / 2.0
BOX_Y1 = CY + BOX_W / 2.0
SIX_L = 5.5
PEN_SPOT = 11.0
CIRCLE_R = 9.15

DT = 1.0 / 30.0          # simulation step
AI_INTERVAL = 6          # ticks between decisions per player (0.2 s)
G = 9.81
K_DRAG = 0.0133          # quadratic air drag of a size-5 football (1/m)
