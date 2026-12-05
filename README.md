# Intelligent Robotics (ASY2) — labs

Six labs of 180 minutes on the 2D simulator [ir-mecanum-lab](https://github.com/christianpfitzner/ir-mecanum-lab),
ROS 2 Jazzy, Python. One repository per lab; the handout is `docs/*.pdf` in each, the same text is in its wiki.

| # | lab | what you build | script | repository | handout | wiki | questions |
|---|---|---|---|---|---|---|---|
| 1 | Kinematics and odometry | differential and mecanum drive as ROS 2 nodes | cycle 1 | [ohm-odometry](https://github.com/christianpfitzner/ohm-odometry) | [odometry.pdf](https://github.com/christianpfitzner/ohm-odometry/blob/master/docs/odometry.pdf) | [wiki](https://github.com/christianpfitzner/ohm-odometry/wiki) | [Q&A](https://github.com/christianpfitzner/ohm-odometry/discussions) |
| 2 | Polygon map | lines and a circle from one scan: least squares, RANSAC | cycle 2 | [ohm-polygon-map](https://github.com/christianpfitzner/ohm-polygon-map) | [polygon_map.pdf](https://github.com/christianpfitzner/ohm-polygon-map/blob/master/docs/polygon_map.pdf) | [wiki](https://github.com/christianpfitzner/ohm-polygon-map/wiki) | [Q&A](https://github.com/christianpfitzner/ohm-polygon-map/discussions) |
| 3 | Kalman filter | the pose from GPS, then from GPS and odometry | cycle 3 | [ohm-kalman-localization](https://github.com/christianpfitzner/ohm-kalman-localization) | [kalman.pdf](https://github.com/christianpfitzner/ohm-kalman-localization/blob/master/docs/kalman.pdf) | [wiki](https://github.com/christianpfitzner/ohm-kalman-localization/wiki) | [Q&A](https://github.com/christianpfitzner/ohm-kalman-localization/discussions) |
| 4 | ICP | scan matching after Besl and McKay, alone and with odometry | cycle 4 | [ohm_icp](https://github.com/christianpfitzner/ohm_icp) | [icp.pdf](https://github.com/christianpfitzner/ohm_icp/blob/master/docs/icp.pdf) | [wiki](https://github.com/christianpfitzner/ohm_icp/wiki) | [Q&A](https://github.com/christianpfitzner/ohm_icp/discussions) |
| 5 | Navigation | reactive avoidance, Dijkstra on a grid, drive the path and plan again | cycle 5 | [ohm-navigation](https://github.com/christianpfitzner/ohm-navigation) | [navigation.pdf](https://github.com/christianpfitzner/ohm-navigation/blob/master/docs/navigation.pdf) | [wiki](https://github.com/christianpfitzner/ohm-navigation/wiki) | [Q&A](https://github.com/christianpfitzner/ohm-navigation/discussions) |
| 6 | Reinforcement learning | tabular Q-learning: on the grid, then the robot learns to drive from its scan | cycle 7 | [ohm-reinforcement-learning](https://github.com/christianpfitzner/ohm-reinforcement-learning) | [rl.pdf](https://github.com/christianpfitzner/ohm-reinforcement-learning/blob/master/docs/rl.pdf) | [wiki](https://github.com/christianpfitzner/ohm-reinforcement-learning/wiki) | [Q&A](https://github.com/christianpfitzner/ohm-reinforcement-learning/discussions) |

## Install

Fork the lab of the day first, then clone your fork. Everything into one workspace:

```bash
./clone.sh                 # simulator and all labs into ~/ros2_ws/src; an existing checkout is pulled
cd ~/ros2_ws && colcon build --symlink-install && source install/setup.bash
```

`./clone.sh --https` clones without an SSH key, `./clone.sh --dir <workspace>/src` somewhere else.

## Run

Each lab: `ros2 launch <package> <lab>.launch.py` in terminal 1, your node in terminal 2. The exact commands are in
the README and on the first pages of the handout of each lab.

## Wiki

The handout of a lab as the GitHub wiki of its repository, one page per section (needs latexmk, pdftoppm):

```bash
git clone git@github.com:christianpfitzner/ohm-kalman-localization.wiki.git ../ohm-kalman-localization.wiki
python3 tools/make_wiki.py ../ohm-kalman-localization ../ohm-kalman-localization.wiki
```

Then commit and push in the wiki folder. Every task box links its lines in `student/` and shows the placeholder
there, so run it again after every change of the handout or of a template. Whether that is needed:

```bash
python3 tools/make_wiki.py --check ../ohm-kalman-localization ../ohm-kalman-localization.wiki
```

`.github/workflows/wikis.yml` runs this check for every lab each morning and on every push here.
