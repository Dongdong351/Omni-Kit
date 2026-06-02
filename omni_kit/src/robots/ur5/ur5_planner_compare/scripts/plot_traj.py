#!/usr/bin/env python3
"""plan_traj_*.csv → joint position/velocity 그래프 + TCP(tool0) 궤적 PNG.

system matplotlib 은 NumPy 2.x 와 충돌하므로 별도 venv 에서 실행:
  python3 -m venv /tmp/plot_venv
  /tmp/plot_venv/bin/pip install numpy matplotlib
  /tmp/plot_venv/bin/python plot_traj.py

인자 없이 실행하면 /tmp/plan_traj_*.csv 전부 처리.
인자로 CSV 경로를 주면 그 파일들만 처리 (예: PTP.csv LIN.csv).

출력 (/tmp):
  plan_traj_NNN.png  — CSV 1개당, 상단 position + 하단 velocity
  plan_compare.png   — CSV 2개 이상일 때 joint position 좌우 비교
  plan_tcp.png       — TCP(tool0) 궤적: 3D + 옆모습(XZ) 한 장
                       PTP 는 곡선, LIN 은 직선으로 갈림 (가장 드라마틱)

TCP 위치는 UR5 표준 DH 파라미터 FK 로 계산 (시각화 목적 — 직선/곡선 형태만 보면 됨).
"""
import csv
import glob
import os
import sys

import numpy as np

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401  (3d projection 등록용)


JOINT_SHORT = {
    "shoulder_pan_joint": "shoulder_pan",
    "shoulder_lift_joint": "shoulder_lift",
    "elbow_joint": "elbow",
    "wrist_1_joint": "wrist_1",
    "wrist_2_joint": "wrist_2",
    "wrist_3_joint": "wrist_3",
}
COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#e377c2", "#9467bd"]
TRAJ_COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e"]
OUT_DIR = "/tmp"

# UR5 표준 DH 파라미터 (d, a, alpha) — tool0(flange) 까지
UR5_DH = [
    (0.089159, 0.0, np.pi / 2),
    (0.0, -0.425, 0.0),
    (0.0, -0.39225, 0.0),
    (0.10915, 0.0, np.pi / 2),
    (0.09465, 0.0, -np.pi / 2),
    (0.0823, 0.0, 0.0),
]


def dh_transform(theta, d, a, alpha):
    ct, st = np.cos(theta), np.sin(theta)
    ca, sa = np.cos(alpha), np.sin(alpha)
    return np.array(
        [
            [ct, -st * ca, st * sa, a * ct],
            [st, ct * ca, -ct * sa, a * st],
            [0.0, sa, ca, d],
            [0.0, 0.0, 0.0, 1.0],
        ]
    )


def ur5_fk(joints):
    """joints: 6 rad (shoulder_pan..wrist_3) → tool0 (x,y,z) in base frame."""
    T = np.eye(4)
    for theta, (d, a, alpha) in zip(joints, UR5_DH):
        T = T @ dh_transform(theta, d, a, alpha)
    return T[0:3, 3]


def load_csv(path):
    with open(path) as f:
        r = csv.reader(f)
        header = next(r)
        rows = [[float(x) for x in row] for row in r]
    data = {h: [row[i] for row in rows] for i, h in enumerate(header)}
    return header, data


def joint_names(header):
    return [h[:-4] for h in header if h.endswith("_pos")]


def tcp_track(header, data):
    """trajectory 전체의 TCP(tool0) 위치 배열 → (xs, ys, zs)."""
    jnames = joint_names(header)
    n = len(data["time_from_start"])
    xs, ys, zs = [], [], []
    for k in range(n):
        joints = [data[f"{jn}_pos"][k] for jn in jnames]
        x, y, z = ur5_fk(joints)
        xs.append(x)
        ys.append(y)
        zs.append(z)
    return xs, ys, zs


def plot_one(path):
    header, data = load_csv(path)
    t = data["time_from_start"]
    jnames = joint_names(header)
    base = os.path.splitext(os.path.basename(path))[0]
    dur = t[-1] if t else 0.0

    fig, (ax_p, ax_v) = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
    for i, jn in enumerate(jnames):
        short = JOINT_SHORT.get(jn, jn)
        c = COLORS[i % len(COLORS)]
        ax_p.plot(t, data[f"{jn}_pos"], label=short, color=c, linewidth=2)
        ax_v.plot(t, data[f"{jn}_vel"], label=short, color=c, linewidth=2)

    ax_p.set_title(f"{base}  —  joint position  (duration {dur:.2f} s)")
    ax_p.set_ylabel("position (rad)")
    ax_p.grid(True, alpha=0.3)
    ax_p.legend(loc="best", fontsize=8, ncol=2)

    ax_v.set_title("joint velocity")
    ax_v.set_xlabel("time (s)")
    ax_v.set_ylabel("velocity (rad/s)")
    ax_v.grid(True, alpha=0.3)
    ax_v.legend(loc="best", fontsize=8, ncol=2)

    fig.tight_layout()
    out = os.path.join(OUT_DIR, f"{base}.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"saved {out}")
    return base, header, data


def plot_compare(loaded):
    n = len(loaded)
    fig, axes = plt.subplots(1, n, figsize=(7 * n, 5), sharey=True)
    if n == 1:
        axes = [axes]
    for ax, (base, header, data) in zip(axes, loaded):
        t = data["time_from_start"]
        jnames = joint_names(header)
        dur = t[-1] if t else 0.0
        for i, jn in enumerate(jnames):
            short = JOINT_SHORT.get(jn, jn)
            ax.plot(
                t,
                data[f"{jn}_pos"],
                label=short,
                color=COLORS[i % len(COLORS)],
                linewidth=2,
            )
        ax.set_title(f"{base}  (duration {dur:.2f} s)")
        ax.set_xlabel("time (s)")
        ax.grid(True, alpha=0.3)
    axes[0].set_ylabel("joint position (rad)")
    axes[-1].legend(loc="best", fontsize=8, ncol=2)
    fig.suptitle("plan trajectory — joint position comparison", fontsize=13)
    fig.tight_layout()
    out = os.path.join(OUT_DIR, "plan_compare.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"saved {out}")


def plot_tcp(loaded):
    """TCP(tool0) 궤적 — 3D + 옆모습(XZ) 한 장. PTP 곡선 / LIN 직선이 갈림."""
    fig = plt.figure(figsize=(14, 6))
    ax3d = fig.add_subplot(1, 2, 1, projection="3d")
    axxz = fig.add_subplot(1, 2, 2)

    for idx, (base, header, data) in enumerate(loaded):
        xs, ys, zs = tcp_track(header, data)
        c = TRAJ_COLORS[idx % len(TRAJ_COLORS)]
        ax3d.plot(xs, ys, zs, label=base, color=c, linewidth=2.5)
        axxz.plot(xs, zs, label=base, color=c, linewidth=2.5)
        # start(원)/end(사각) 표시 — 첫 trajectory 기준만 (start/goal 공통)
        if idx == 0:
            ax3d.scatter([xs[0]], [ys[0]], [zs[0]], color="black", s=50, marker="o")
            ax3d.scatter([xs[-1]], [ys[-1]], [zs[-1]], color="black", s=60, marker="s")
            axxz.scatter([xs[0]], [zs[0]], color="black", s=50, marker="o", zorder=5)
            axxz.scatter([xs[-1]], [zs[-1]], color="black", s=60, marker="s", zorder=5)

    ax3d.set_xlabel("X (m)")
    ax3d.set_ylabel("Y (m)")
    ax3d.set_zlabel("Z (m)")
    ax3d.set_title("TCP trajectory — 3D")
    ax3d.legend(loc="best", fontsize=9)
    ax3d.view_init(elev=22, azim=-60)

    axxz.set_xlabel("X (m)")
    axxz.set_ylabel("Z (m)")
    axxz.set_title("TCP trajectory — side view (XZ)")
    axxz.grid(True, alpha=0.3)
    axxz.legend(loc="best", fontsize=9)
    axxz.set_aspect("equal", adjustable="datalim")

    fig.suptitle(
        "TCP (tool0) path  —  ● start  ■ goal   |   PTP=curve, LIN=straight",
        fontsize=12,
    )
    fig.tight_layout()
    out = os.path.join(OUT_DIR, "plan_tcp.png")
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"saved {out}")


def main():
    files = sorted(sys.argv[1:]) or sorted(glob.glob("/tmp/plan_traj_*.csv"))
    if not files:
        print("no plan_traj_*.csv found")
        return
    loaded = [plot_one(f) for f in files]
    if len(loaded) >= 2:
        plot_compare(loaded)
    plot_tcp(loaded)


if __name__ == "__main__":
    main()
