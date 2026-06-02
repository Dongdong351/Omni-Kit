# ROS2 환경 source overlay (ros2 base → image-baked → host workspace).
source /opt/ros/humble/setup.bash
[ -f /opt/voice_robot_ws/omni_kit/install/setup.bash ] && source /opt/voice_robot_ws/omni_kit/install/setup.bash
[ -f /workspace/omni_kit/install/setup.bash ] && source /workspace/omni_kit/install/setup.bash
cd /workspace/omni_kit
export ROS_DOMAIN_ID=3

# 색상 + alias (interactive bash 가독성).
if [ -x /usr/bin/dircolors ]; then
    test -r ~/.dircolors && eval "$(dircolors -b ~/.dircolors)" || eval "$(dircolors -b)"
    alias ls='ls --color=auto'
    alias grep='grep --color=auto'
    alias fgrep='fgrep --color=auto'
    alias egrep='egrep --color=auto'
fi

alias ll='ls -alF'
alias la='ls -A'
alias l='ls -CF'

if [ -f ~/.bash_aliases ]; then
    . ~/.bash_aliases
fi

# 컬러 prompt (user@host:cwd$).
PS1='\[\e[32m\]\u@\h\[\e[0m\]:\[\e[34m\]\w\[\e[0m\]\$ '
