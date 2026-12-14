"""MuJoCo fizik dünyası: labirent duvarları + dört pervaneli drone + lidar.

Drone, gövdeye bağlı 4 motor itkisiyle uçar. Her motor kendi kolunun ucunda
yukarı doğru kuvvet ve pervane dönüşünden kaynaklı bir tepki torku üretir.
Uçuş kontrolcüsü SE(3) geometrik kontrolcüdür (Lee, Leok, McClamroch 2010).
"""
from __future__ import annotations

import math

import mujoco
import numpy as np

from .maze import Maze

G = 9.81
MASS = 1.2                                   # kg
INERTIA = np.array([0.0123, 0.0123, 0.0224])  # kg m^2
ARM = 0.20                                   # motor-merkez mesafesi (m)
KM = 0.016                                   # tork/itki oranı (m)
FMAX = 8.0                                   # motor başına azami itki (N)
FLIGHT_Z = 0.9                               # seyir irtifası (m)
TIMESTEP = 0.002                             # 500 Hz fizik

_R = ARM / math.sqrt(2)
# (x, y, dönüş yönü) — X düzeni, gövde önü +x
ROTORS = [(_R, _R, +1), (-_R, _R, -1), (-_R, -_R, +1), (_R, -_R, -1)]

LIDAR_RAYS = 90          # 4 derecede bir ışın
LIDAR_RANGE = 8.0        # m
LIDAR_NOISE = 0.008      # m (gauss)


def build_xml(maze: Maze) -> str:
    sx, sy = maze.center(maze.start)
    h = maze.wall_h
    walls = []
    for k, (cx, cy, hx, hy) in enumerate(maze.wall_boxes()):
        walls.append(
            f'<geom name="duvar{k}" type="box" pos="{cx:.4f} {cy:.4f} {h/2:.4f}" '
            f'size="{hx:.4f} {hy:.4f} {h/2:.4f}" group="0" rgba=".5 .55 .65 1"/>'
        )
    arms, motors, sites, acts = [], [], [], []
    for i, (x, y, s) in enumerate(ROTORS):
        arms.append(f'<geom type="capsule" fromto="0 0 0 {x:.4f} {y:.4f} 0" size="0.012" group="1" mass="0"/>')
        motors.append(f'<geom type="cylinder" pos="{x:.4f} {y:.4f} 0.02" size="0.11 0.006" group="1" mass="0"/>')
        lx, ly = 0.55 * x, 0.55 * y
        motors.append(f'<geom type="capsule" fromto="{lx:.4f} {ly:.4f} -0.03 {lx*1.15:.4f} {ly*1.15:.4f} -0.10" size="0.008" group="1" mass="0"/>')
        sites.append(f'<site name="m{i}" pos="{x:.4f} {y:.4f} 0.02"/>')
        acts.append(f'<motor name="motor{i}" site="m{i}" gear="0 0 1 0 0 {s*KM:.4f}" ctrllimited="true" ctrlrange="0 {FMAX}"/>')
    return f"""
<mujoco model="llm_labirent_drone">
  <compiler angle="radian"/>
  <option timestep="{TIMESTEP}" integrator="implicitfast" gravity="0 0 -{G}"/>
  <worldbody>
    <geom name="zemin" type="plane" size="80 80 0.1" group="2" friction="1 0.005 0.0001"/>
    {''.join(walls)}
    <body name="drone" pos="{sx:.4f} {sy:.4f} 0.12">
      <freejoint name="kok"/>
      <inertial pos="0 0 0" mass="{MASS}" diaginertia="{INERTIA[0]} {INERTIA[1]} {INERTIA[2]}"/>
      <geom name="govde" type="box" size="0.08 0.06 0.035" group="1" mass="0"/>
      {''.join(arms)}
      {''.join(motors)}
      {''.join(sites)}
    </body>
  </worldbody>
  <actuator>
    {''.join(acts)}
  </actuator>
</mujoco>
"""


def _min_jerk(tau: float):
    tau = min(max(tau, 0.0), 1.0)
    s = tau ** 3 * (10 - 15 * tau + 6 * tau ** 2)
    ds = 30 * tau ** 2 * (1 - tau) ** 2
    dds = 60 * tau * (1 - tau) * (1 - 2 * tau)
    return s, ds, dds


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


class Segment:
    """Konum ve yön için minimum-sarsıntı (min-jerk) yörünge parçası."""

    def __init__(self, t0, p0, p1, yaw0, yaw1, duration):
        self.t0 = t0
        self.p0 = np.array(p0, float)
        self.p1 = np.array(p1, float)
        self.yaw0 = yaw0
        self.dyaw = wrap(yaw1 - yaw0)
        self.T = max(duration, 1e-3)

    def sample(self, t):
        s, ds, dds = _min_jerk((t - self.t0) / self.T)
        d = self.p1 - self.p0
        return (self.p0 + d * s, d * ds / self.T, d * dds / self.T ** 2,
                wrap(self.yaw0 + self.dyaw * s))

    def done(self, t):
        return t - self.t0 >= self.T


class GeometricController:
    def __init__(self):
        self.kp = np.array([6.0, 6.0, 10.0])
        self.kd = np.array([4.4, 4.4, 5.7])
        self.ki = np.array([0.6, 0.6, 2.5])
        self.kR = np.array([1.6, 1.6, 0.55])
        self.kW = np.array([0.22, 0.22, 0.19])
        self.iacc = np.zeros(3)
        A = np.array([
            [1, 1, 1, 1],
            [y for (_, y, _) in ROTORS],
            [-x for (x, _, _) in ROTORS],
            [s * KM for (_, _, s) in ROTORS],
        ], float)
        self.Ainv = np.linalg.inv(A)

    def reset(self):
        self.iacc[:] = 0

    def compute(self, p, v, R, w, p_ref, v_ref, a_ref, yaw_ref, dt):
        ep = p_ref - p
        ev = v_ref - v
        self.iacc = np.clip(self.iacc + ep * dt, -0.6, 0.6)
        # + sürtünme ön-beslemesi (dünya modelindeki -0.25 v kuvvetini telafi eder)
        acc = self.kp * ep + self.kd * ev + self.ki * self.iacc + a_ref + 0.25 * v_ref / MASS
        h = math.hypot(acc[0], acc[1])
        if h > 4.0:                              # eğim sınırı (~22°)
            acc[:2] *= 4.0 / h
        acc[2] = max(acc[2], -6.0)
        F = MASS * (acc + np.array([0, 0, G]))
        b3d = F / np.linalg.norm(F)
        b1c = np.array([math.cos(yaw_ref), math.sin(yaw_ref), 0.0])
        b2d = np.cross(b3d, b1c)
        b2d /= np.linalg.norm(b2d)
        b1d = np.cross(b2d, b3d)
        Rd = np.column_stack((b1d, b2d, b3d))
        E = 0.5 * (Rd.T @ R - R.T @ Rd)
        eR = np.array([E[2, 1], E[0, 2], E[1, 0]])
        tau = -self.kR * eR - self.kW * w + np.cross(w, INERTIA * w)
        T = float(F @ R[:, 2])
        f = self.Ainv @ np.array([T, tau[0], tau[1], tau[2]])
        return np.clip(f, 0.0, FMAX)


class World:
    """Fizik dünyası + drone kontrolü + lidar."""

    def __init__(self, maze: Maze):
        self.maze = maze
        self.model = mujoco.MjModel.from_xml_string(build_xml(maze))
        self.data = mujoco.MjData(self.model)
        self.bid = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_BODY, "drone")
        self.wall_geoms = {g for g in range(self.model.ngeom) if self.model.geom_group[g] == 0}
        mujoco.mj_forward(self.model, self.data)
        self.t = 0.0
        self.ctrl = GeometricController()
        self.armed = False
        self.motors = np.zeros(4)
        p = self.pos()
        self.hold_p = np.array([p[0], p[1], p[2]])
        self.hold_yaw = math.pi / 2           # başlangıçta kuzeye bakar
        self._set_yaw(self.hold_yaw)
        self.seg: Segment | None = None
        self.ref = (self.hold_p.copy(), np.zeros(3), np.zeros(3), self.hold_yaw)
        self.collisions = 0
        self._in_contact = False
        self.distance = 0.0
        self._last_p = self.pos().copy()
        # lidar tamponları
        ang = np.arange(LIDAR_RAYS) * (2 * math.pi / LIDAR_RAYS)
        self.lidar_angles = ang                 # gövdeye göre (0 = ön)
        self._ray_dirs = np.zeros(LIDAR_RAYS * 3)
        self._ray_geom = np.zeros(LIDAR_RAYS, np.int32)
        self._ray_dist = np.zeros(LIDAR_RAYS)
        self._rng = np.random.default_rng(maze.seed)
        self.lidar = np.full(LIDAR_RAYS, LIDAR_RANGE)

    # ---------------------------------------------------------------- durum
    def _set_yaw(self, yaw):
        self.data.qpos[3:7] = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        mujoco.mj_forward(self.model, self.data)

    def pos(self):
        return self.data.qpos[0:3]

    def vel(self):
        return self.data.qvel[0:3]

    def rot(self):
        return self.data.xmat[self.bid].reshape(3, 3)

    def yaw(self):
        R = self.rot()
        return math.atan2(R[1, 0], R[0, 0])

    def rpy(self):
        R = self.rot()
        roll = math.atan2(R[2, 1], R[2, 2])
        pitch = math.asin(max(-1.0, min(1.0, -R[2, 0])))
        return roll, pitch, math.atan2(R[1, 0], R[0, 0])

    # ---------------------------------------------------------------- komutlar
    def go_to(self, p1, yaw1, duration):
        p0, _, _, yaw0 = self.ref
        self.seg = Segment(self.t, p0, p1, yaw0, yaw1, duration)

    def segment_done(self):
        return self.seg is None or self.seg.done(self.t)

    def settled(self, pos_tol=0.12, vel_tol=0.2):
        p_ref = self.ref[0]
        return (np.linalg.norm(self.pos() - p_ref) < pos_tol
                and np.linalg.norm(self.vel()) < vel_tol)

    # ---------------------------------------------------------------- adım
    def step(self, n: int = 1):
        m, d = self.model, self.data
        for _ in range(n):
            if self.seg is not None:
                self.ref = self.seg.sample(self.t)
            p_ref, v_ref, a_ref, yaw_ref = self.ref
            if self.armed:
                R = d.xmat[self.bid].reshape(3, 3)
                f = self.ctrl.compute(d.qpos[0:3], d.qvel[0:3], R, d.qvel[3:6],
                                      p_ref, v_ref, a_ref, yaw_ref, TIMESTEP)
            else:
                f = np.zeros(4)
            self.motors = f
            d.ctrl[:] = f
            # basit hava sürtünmesi
            d.xfrc_applied[self.bid, 0:3] = -0.25 * d.qvel[0:3]
            mujoco.mj_step(m, d)
            self.t += TIMESTEP
        self._check_contacts()
        p = self.pos()
        self.distance += float(np.linalg.norm(p[:2] - self._last_p[:2]))
        self._last_p = p.copy()

    def _check_contacts(self):
        d = self.data
        touching = False
        for i in range(d.ncon):
            c = d.contact[i]
            if c.geom1 in self.wall_geoms or c.geom2 in self.wall_geoms:
                touching = True
                break
        if touching and not self._in_contact:
            self.collisions += 1
        self._in_contact = touching

    # ---------------------------------------------------------------- lidar
    def scan(self):
        """Yatay düzlemde 360° tarama (gimbal ile sabitlenmiş 2D lidar)."""
        p = self.pos().copy()
        p[2] += 0.07
        yaw = self.yaw()
        a = self.lidar_angles + yaw
        dirs = self._ray_dirs.reshape(-1, 3)
        dirs[:, 0] = np.cos(a)
        dirs[:, 1] = np.sin(a)
        dirs[:, 2] = 0.0
        group = np.array([1, 0, 0, 0, 0, 0], np.uint8)
        mujoco.mj_multiRay(self.model, self.data, p, self._ray_dirs, group, True,
                           self.bid, self._ray_geom, self._ray_dist, None,
                           LIDAR_RAYS, LIDAR_RANGE)
        dist = self._ray_dist.copy()
        dist[(dist < 0) | (dist > LIDAR_RANGE)] = LIDAR_RANGE
        hit = dist < LIDAR_RANGE - 1e-6
        dist[hit] += self._rng.normal(0, LIDAR_NOISE, hit.sum())
        self.lidar = np.clip(dist, 0.05, LIDAR_RANGE)
        return self.lidar

    def distance_world_dir(self, world_angle: float, half_width_deg: float = 6.0):
        """Verilen dünya açısı yönündeki ışınların medyan mesafesi."""
        rel = (world_angle - self.yaw()) % (2 * math.pi)
        diff = np.abs(((self.lidar_angles - rel) + math.pi) % (2 * math.pi) - math.pi)
        sel = self.lidar[diff <= math.radians(half_width_deg)]
        if sel.size == 0:
            return float(self.lidar[np.argmin(diff)])
        return float(np.median(sel))
