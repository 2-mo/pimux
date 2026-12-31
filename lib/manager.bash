# pimux-managed: interactive manager, sourced by the standalone Bash launcher.
# Run outside application panes; inside tmux this lives in a client-local popup.
session_pin_names() {
    local file=${PIMUX_PINS_FILE:-$HOME/.config/pimux/pinned-sessions} socket name
    [[ -f $file ]] || return 0
    while IFS=$'\t' read -r socket name; do
        [[ $socket != "$PIMUX_TARGET_SOCKET" ]] || printf '%s\n' "$name"
    done < "$file"
}

toggle_session_pin() (
    local target=$1 file=${PIMUX_PINS_FILE:-$HOME/.config/pimux/pinned-sessions}
    local name socket saved temporary found=false
    target=$(logical_session "$target")
    name=$(tmux display-message -p -t "$target:" '#{session_name}') || return
    [[ ! $name =~ [[:cntrl:]] ]] || return 1
    mkdir -p -- "$(dirname -- "$file")"
    exec 9>"${file}.lock"
    pimux_lock 9
    temporary=$(mktemp "${file}.new.XXXXXX")
    trap 'rm -f -- "$temporary"' EXIT
    if [[ -f $file ]]; then
        while IFS=$'\t' read -r socket saved; do
            if [[ $socket == "$PIMUX_TARGET_SOCKET" && $saved == "$name" ]]; then found=true
            else printf '%s\t%s\n' "$socket" "$saved" >> "$temporary"; fi
        done < "$file"
    fi
    [[ $found == true ]] || printf '%s\t%s\n' "$PIMUX_TARGET_SOCKET" "$name" >> "$temporary"
    mv -- "$temporary" "$file"
)

# Check the process and all selected IDs in the same tmux command queue as
# the close. A new server can reuse IDs, and another client can move a pane
# between drawing the confirmation and the user replying.
manager_close() {
    local pid=$1 sid=$2 wid=$3 pane=$4 guard command target other result
    [[ $pid =~ ^[0-9]+$ && $sid =~ ^\$[0-9]+$ ]] || return 1
    guard='#{&&:#{==:#{pid},'"$pid"'},#{==:#{session_id},'"$sid"'}}'
    target="$sid:"
    if [[ -n $wid ]]; then
        [[ $wid =~ ^@[0-9]+$ ]] || return 1
        target+="$wid"
        guard='#{&&:'"$guard"',#{==:#{window_id},'"$wid"'}}'
        command="kill-window -t '$target'"
        if [[ -n $pane ]]; then
            [[ $pane =~ ^%[0-9]+$ ]] || return 1
            target+=".$pane"
            guard='#{&&:'"$guard"',#{==:#{pane_id},'"$pane"'}}'
            command="kill-pane -t '$target'"
        fi
    else
        # Include grouped client views of this logical root, never other groups.
        command="kill-session -t '$sid'"
        while read -r other; do
            [[ $other =~ ^\$[0-9]+$ && $other != "$sid" ]] || continue
            if [[ $(logical_session "$other") == "$sid" ]]; then
                command="kill-session -t '$other' ; $command"
            fi
        done < <(tmux list-sessions -f '#{?@pimux_view,1,0}' -F '#{session_id}' 2>/dev/null)
    fi
    result=$(tmux if-shell -F -t "$target" "$guard" "$command" 'display-message -p PIMUX_STALE' 2>/dev/null) || return 1
    [[ $result != PIMUX_STALE ]]
}

manager() (
    local return_home=${PIMUX_RETURN_HOME:-}
    unset PIMUX_RETURN_HOME
    local client=${1:-} expand_current=${2:-} selected=0 offset=0 rows cols visible
    local sid wid key answer name current='' error='' i count root resized=false
    local query='' query_cursor=0 searching=false suggestion current_window='' current_pane='' preview_target pane
    local navigation=false nav_index nav_position=0 nav_id=manager nav_focus=false nav_offset=0
    local server_pid ui_pid ui_in ui_out terminal_fd action_file action_id motion_delay
    local nav_identity nav_parent nav_key repaint=false search_root='' search_window='' search_offset=0
    local -a roots=() windows=() panes=() pane_indices=()
    local -a nav_ids=() nav_parents=() nav_keys=() nav_visible=()
    local -A nav_expanded=([workspace]=1 [resources]=1 [network]=1 [settings]=1)
    local -A expanded=()
    if [[ -n $client ]]; then
        current=$(logical_session "$(client_session "$client")")
        [[ $expand_current != windows ]] || expanded[$current]=1
    fi
    local terminal_mode
    terminal_mode=$(stty -g)
    restore_manager() {
        stty "$terminal_mode"
        printf '\033[?1000l\033[?1006l\033[0m\033[?7h\033[?25h\033[?1049l'
    }
    enter_manager() {
        repaint=true
        stty -icanon -echo min 1 time 0
        printf '\033[?1049h\033[?25l\033[?7l\033[?1000h\033[?1006h'
    }
    manager_view() {
        current=${roots[selected]:-}; current_window=${windows[selected]:-}; current_pane=${panes[selected]:-}
        restore_manager
        load_gpu
        if [[ $1 == __update ]]; then ("$PIMUX_LAUNCHER" "$@") || true
        else (python_view "$@") || true; fi
        enter_manager
    }
    manager_navigation() {
        nav_visible=()
        for nav_index in "${!nav_ids[@]}"; do
            nav_parent=${nav_parents[nav_index]}
            if [[ -z $nav_parent || ${nav_expanded[$nav_parent]:-0} == 1 ]]; then
                [[ ${nav_ids[nav_index]} != "$nav_id" ]] || nav_position=${#nav_visible[@]}
                nav_visible+=("$nav_index")
            fi
        done
        (( nav_position < ${#nav_visible[@]} )) || nav_position=0
        nav_id=${nav_ids[${nav_visible[nav_position]}]}
        (( nav_position >= nav_offset )) || nav_offset=$nav_position
        (( nav_position < nav_offset + visible )) || nav_offset=$((nav_position - visible + 1))
        i=$((${#nav_visible[@]} > visible ? ${#nav_visible[@]} - visible : 0))
        (( nav_offset <= i )) || nav_offset=$i
    }
    manager_render() {
        local index page_size opened='' prior_selected=$selected prior_offset=$offset prior_focus=$nav_focus
        for index in "${!expanded[@]}"; do
            [[ ${expanded[$index]} != 1 ]] || opened+=" $index"
        done
        {
            if [[ $repaint == true ]]; then printf '\n'; repaint=false; fi
            printf '%s\0' "$PIMUX_LANGUAGE" "$cols" "$rows" "$selected" "$offset" "$visible" \
                "$searching" "$query" "$query_cursor" "${error//$'\n'/ }" "$nav_focus" \
                "$nav_id" "$nav_offset" "$current" "$current_window" "$current_pane"
            printf '%s' "$opened"
            for index in "${nav_visible[@]}"; do
                printf '\0%s%s' "${nav_expanded[${nav_ids[index]}]:-0}" "${nav_ids[index]}"
            done
            printf '\n'
        } >&"$ui_in"
        read -r -u "$ui_out" count selected offset nav_focus server_pid page_size motion_delay || return 1
        if [[ $count == resize ]]; then
            cols=$selected; rows=$offset; selected=$prior_selected; offset=$prior_offset; nav_focus=$prior_focus
            return 0
        fi
        roots=(); windows=(); panes=(); pane_indices=()
        for ((index=offset; index<offset+page_size; index++)); do
            IFS='|' read -r -u "$ui_out" "roots[$index]" "windows[$index]" "panes[$index]" "pane_indices[$index]" || return 1
        done
        current=''; current_window=''; current_pane=''
    }
    manager_read_key() {
        # Bash grants each animation frame only while it still owns the TTY.
        # The renderer never writes asynchronously into tmux or a prompt.
        while [[ -n $motion_delay ]]; do
            if read_ui_key "$motion_delay"; then return 0
            elif (( $? <= 128 )); then return 1; fi
            [[ $resized == false ]] || return 1
            printf 'tick\n' >&"$ui_in" || return 1
            read -r -u "$ui_out" motion_delay || return 1
        done
        read_ui_key
    }
    manager_check_target() {
        local sid=${roots[selected]} wid=${windows[selected]} pane=${panes[selected]}
        local target="$sid:$wid" expected="$server_pid $sid" format='#{pid} #{session_id}'
        if [[ -n $wid ]]; then
            expected+=" $wid"; format+=' #{window_id}'
        fi
        if [[ -n $pane ]]; then
            target+=".$pane"; expected+=" $pane"; format+=' #{pane_id}'
        fi
        [[ $(tmux display-message -p -t "$target" "$format" 2>/dev/null) == "$expected" ]]
    }
    finish_manager() {
        [[ -z ${action_file:-} ]] || rm -f -- "$action_file"
        restore_manager
        exec {ui_in}>&-
        wait "$ui_pid"
    }
    load_gpu
    # Keep Rich and the tmux index warm for the lifetime of this manager only.
    # Screen output goes directly to the TTY; fd 3 acknowledges completed frames.
    exec {terminal_fd}>&1
    coproc PIMUX_RENDER {
        python_view manager_ui "${PIMUX_COMMAND[0]}" "$PIMUX_TARGET_SOCKET" \
            "${PIMUX_PINS_FILE:-$HOME/.config/pimux/pinned-sessions}" 3>&1 >&"$terminal_fd"
    }
    ui_pid=$PIMUX_RENDER_PID; ui_in=${PIMUX_RENDER[1]}; ui_out=${PIMUX_RENDER[0]}
    exec {terminal_fd}>&-
    trap finish_manager EXIT
    trap 'exit 130' INT TERM HUP
    trap 'resized=true' WINCH
    while IFS='|' read -r -u "$ui_out" nav_identity nav_parent nav_key && [[ -n $nav_identity ]]; do
        nav_ids+=("$nav_identity"); nav_parents+=("$nav_parent"); nav_keys+=("$nav_key")
    done
    (( ${#nav_ids[@]} )) || return 1
    enter_manager
    read -r rows cols < <(stty size)
    while :; do
        load_language
        visible=$((rows > 8 ? rows - 8 : 1))
        manager_navigation
        manager_render
        [[ $count != resize ]] || continue
        error=''
        key=''
        resized=false
        manager_read_key || { [[ $resized == true ]] && continue; return; }
        key=$PIMUX_KEY
        navigation=false
        [[ $key != ignored ]] || continue
        if [[ $key == $'\t' ]]; then
            if [[ $nav_focus == true ]]; then nav_focus=false; else nav_focus=true; fi
            searching=false
            continue
        fi
        if [[ $key == mouse ]]; then
            if (( PIMUX_MOUSE_BUTTON == 0 && PIMUX_MOUSE_Y == 3 )); then
                if [[ $nav_focus == true ]]; then nav_focus=false
                else nav_focus=true; fi
                searching=false
                continue
            fi
            (( PIMUX_MOUSE_Y >= 4 && PIMUX_MOUSE_Y < 4 + visible )) || continue
            if [[ $nav_focus == true ]]; then
                nav_focus=true; searching=false
                case $PIMUX_MOUSE_BUTTON in
                    64|65)
                        if (( PIMUX_MOUSE_BUTTON == 64 )); then nav_position=$((nav_position > 3 ? nav_position - 3 : 0))
                        else nav_position=$((nav_position + 3)); fi
                        (( nav_position < ${#nav_visible[@]} )) || nav_position=$((${#nav_visible[@]} - 1))
                        nav_id=${nav_ids[${nav_visible[nav_position]}]}
                        continue ;;
                    0)
                        nav_position=$((nav_offset + PIMUX_MOUSE_Y - 4))
                        (( nav_position < ${#nav_visible[@]} )) || continue
                        nav_id=${nav_ids[${nav_visible[nav_position]}]}
                        key=''; navigation=true ;;
                    *) continue ;;
                esac
            else
                nav_focus=false
                case $PIMUX_MOUSE_BUTTON in
                    64|65)
                        if (( PIMUX_MOUSE_BUTTON == 64 )); then offset=$((offset > 3 ? offset - 3 : 0))
                        else offset=$((offset + 3)); fi
                        i=$((count > visible ? count - visible : 0))
                        (( offset <= i )) || offset=$i
                        (( selected >= offset )) || selected=$offset
                        (( selected < offset + visible )) || selected=$((offset + visible - 1))
                        continue ;;
                    0)
                        i=$((offset + PIMUX_MOUSE_Y - 4))
                        if (( count == 0 && i == 0 )) && [[ -z $query && $searching != true ]]; then
                            key=n; navigation=true
                        elif (( i >= count )); then
                            continue
                        elif [[ -z ${windows[i]} ]] && (( PIMUX_MOUSE_X <= 3 )); then
                            selected=$i
                            sid=${roots[i]}
                            if [[ ${expanded[$sid]:-} == 1 ]]; then expanded[$sid]=0
                            else expanded[$sid]=1; fi
                            continue
                        else
                            selected=$i; key=''; navigation=true
                        fi
                        ;;
                    *) continue ;;
                esac
            fi
        fi
        if [[ $nav_focus == true ]]; then
            nav_index=${nav_visible[nav_position]}
            case $key in
                $'\e') nav_focus=false; continue ;;
                $'\e[A'|$'\eOA'|k) (( nav_position == 0 )) || nav_position=$((nav_position - 1)) ;;
                $'\e[B'|$'\eOB'|j) (( nav_position + 1 >= ${#nav_visible[@]} )) || nav_position=$((nav_position + 1)) ;;
                $'\e[D'|$'\eOD'|h)
                    if [[ -n ${nav_parents[nav_index]} ]]; then nav_id=${nav_parents[nav_index]}
                    else nav_expanded[$nav_id]=0; fi
                    continue ;;
                $'\e[C'|$'\eOC'|l)
                    [[ -n ${nav_parents[nav_index]} ]] || nav_expanded[$nav_id]=1
                    continue ;;
                '')
                    if [[ -z ${nav_parents[nav_index]} ]]; then
                        nav_expanded[$nav_id]=$((1 - ${nav_expanded[$nav_id]:-0}))
                        continue
                    fi
                    key=${nav_keys[nav_index]}; navigation=true ;;
            esac
            case $key in
                $'\e[A'|$'\eOA'|k|$'\e[B'|$'\eOB'|j)
                    nav_id=${nav_ids[${nav_visible[nav_position]}]}; continue ;;
            esac
        fi
        if [[ $searching == true && $navigation != true ]]; then
            case $key in
                $'\e[D'|$'\eOD'|$'\002') (( query_cursor == 0 )) || query_cursor=$((query_cursor - 1)); continue ;;
                $'\e[C'|$'\eOC'|$'\006') (( query_cursor == ${#query} )) || query_cursor=$((query_cursor + 1)); continue ;;
                $'\e[H'|$'\eOH'|$'\e[1~'|$'\e[7~'|$'\001') query_cursor=0; continue ;;
                $'\e[F'|$'\eOF'|$'\e[4~'|$'\e[8~'|$'\005') query_cursor=${#query}; continue ;;
                $'\177'|$'\b')
                    if (( query_cursor > 0 )); then
                        query="${query:0:query_cursor-1}${query:query_cursor}"; query_cursor=$((query_cursor - 1))
                    fi ;;
                $'\e[3~') query="${query:0:query_cursor}${query:query_cursor+1}" ;;
                $'\025') query=''; query_cursor=0 ;;
                $'\013') query="${query:0:query_cursor}" ;;
                $'\e') query=''; query_cursor=0; searching=false; selected=0; offset=$search_offset
                    current=$search_root; current_window=$search_window; continue ;;
                $'\004') key=d; navigation=true ;;
                ''|$'\e[A'|$'\eOA'|$'\e[B'|$'\eOB'|$'\e[5~'|$'\e[6~') ;;
                *)
                    if [[ ! $key =~ [[:cntrl:]] ]]; then
                        query="${query:0:query_cursor}$key${query:query_cursor}"; query_cursor=$((query_cursor + ${#key}))
                    fi ;;
            esac
            if [[ $navigation != true ]]; then
                case $key in
                    ''|$'\e[A'|$'\eOA'|$'\e[B'|$'\eOB'|$'\e[5~'|$'\e[6~') ;;
                    *) selected=0; offset=0; continue ;;
                esac
            fi
        fi
        if (( count == 0 )) && [[ -z $key && -z $query && $nav_focus == false && $searching == false ]]; then
            key=n
        fi
        if [[ $key == : || $key == $'\020' ]]; then
            action_file=$(mktemp)
            manager_view menu_ui "$action_file" --home
            action_id=''
            IFS= read -r action_id < "$action_file" || true
            rm -f -- "$action_file"; action_file=''
            key=''
            for i in "${!nav_ids[@]}"; do
                [[ ${nav_ids[i]} != "$action_id" ]] || key=${nav_keys[i]}
            done
            [[ -n $key ]] || continue
        fi
        case $key in
            ''|a|d|p|x)
                if (( count > 0 )) && ! manager_check_target; then
                    repaint=true; error=$(tr_ui '目标已改变，请重新选择。')
                    continue
                fi ;;
        esac
        case $key in
            /)
                if [[ -z $query ]]; then
                    search_root=${roots[selected]:-}; search_window=${windows[selected]:-}; search_offset=$offset
                fi
                nav_focus=false; searching=true; query_cursor=${#query}; selected=0; offset=0 ;;
            r|$'\014') repaint=true ;;
            M) printf 'motion\n' >&"$ui_in" ;;
            s) nav_focus=false ;;
            u) manager_view __update ;;
            q|$'\e') return ;;
            e|o|i)
                local -a context=()
                if [[ -n $client ]]; then
                    sid=$(client_session "$client")
                    context=("${PIMUX_COMMAND[0]}" "$PIMUX_TARGET_SOCKET" "$(tmux display-message -p -t "$sid:" '#{pane_id}')")
                fi
                if [[ $key == i ]]; then manager_view network --client "$client" "${context[@]}"
                elif [[ $key == e ]]; then manager_view environment_ui "${context[@]}"
                else manager_view proxy_ui "${context[@]}"; fi
                ;;
            b)
                [[ $return_home != 1 ]] || return 0
                PIMUX_RETURN_LOCAL=1 manager_view hosts manage --home ;;
            g) manager_view gpu ;;
            f) manager_view disk ;;
            t) manager_view ports ;;
            '?') manager_view utility_ui help "${PIMUX_COMMAND[0]}" "$PIMUX_TARGET_SOCKET" ;;
            $'\e[5~') selected=$((selected > visible ? selected - visible : 0)) ;;
            $'\e[6~') selected=$((selected + visible)) ;;
            $'\e[H'|$'\eOH'|$'\e[1~'|$'\e[7~') selected=0 ;;
            $'\e[F'|$'\eOF'|$'\e[4~'|$'\e[8~') selected=$((count > 0 ? count - 1 : 0)) ;;
            $'\e[A'|$'\eOA'|k) (( selected == 0 )) || selected=$((selected - 1)) ;;
            $'\e[B'|$'\eOB'|j) (( selected + 1 >= count )) || selected=$((selected + 1)) ;;
            $'\e[C'|$'\eOC'|l) (( count == 0 )) || expanded[${roots[selected]}]=1 ;;
            $'\e[D'|$'\eOD'|h)
                if (( count > 0 )); then current=${roots[selected]}; expanded[$current]=0; fi
                ;;
            p)
                (( count > 0 )) || continue
                if toggle_session_pin "${roots[selected]}"; then
                    current=${roots[selected]}; current_window=${windows[selected]}; current_pane=${panes[selected]}
                else error=$(tr_ui '无法保存置顶设置。'); fi
                ;;
            a|d)
                if (( count == 0 )); then error=$(tr_ui '请先选择一个窗口或分屏。'); continue; fi
                current=${roots[selected]}; current_window=${windows[selected]}; current_pane=${panes[selected]}
                preview_target="$current:$current_window"
                if [[ -z $current_window && -n $client ]]; then
                    sid=$(client_session "$client")
                    [[ $(logical_session "$sid") != "$current" ]] || preview_target="$sid:"
                fi
                if [[ $key == d ]]; then
                    manager_view window_details "${PIMUX_COMMAND[0]}" "$PIMUX_TARGET_SOCKET" "$preview_target"
                else
                    pane=${panes[selected]}
                    [[ -n $pane ]] || pane=$(tmux display-message -p -t "$preview_target" '#{pane_id}')
                    manager_view layout_ui "${PIMUX_COMMAND[0]}" "$PIMUX_TARGET_SOCKET" "$pane"
                fi
                ;;
            n)
                repaint=true
                printf '\033[?1000l\033[?1006l\033[%s;1H\033[2K\033[?25h' "$rows"
                stty "$terminal_mode"
                suggestion=$(printf '%s' "${PWD##*/}" | sed 's/[.:$#{}[:cntrl:]]/-/g; s/^-*//')
                name=''; IFS= read -er -i "${suggestion:-work}" \
                    -p $'\001\033[1m\002'"$(tr_ui ' 会话名称（Enter 确认，清空取消）：')"$'\001\033[0m\002' name || name=''
                stty -icanon -echo min 1 time 0
                printf '\033[?25l\033[?1000h\033[?1006h'
                [[ -n $name ]] || continue
                if root=$(ensure_session "$name" 2>&1); then
                    trap - EXIT; finish_manager
                    connect_session "$root" '' "$client"
                    return
                fi
                error=$root
                ;;
            '')
                (( count > 0 )) || continue
                trap - EXIT; finish_manager
                connect_session "${roots[selected]}" "${windows[selected]}" "$client" "${panes[selected]}"
                return
                ;;
            x)
                repaint=true
                (( count > 0 )) || continue
                sid=${roots[selected]}; wid=${windows[selected]}
                printf '\033[%s;1H\033[2K\033[1m' "$rows"
                pane=${panes[selected]}
                if [[ -n $pane ]]; then
                    printf_ui ' 关闭分屏 %s 及其中的程序，影响所有连接？[y/N] ' "${pane_indices[selected]}"
                elif [[ -z $wid ]]; then
                    name=$(tmux display-message -p -t "$sid:" $'#{s/[\001-\037\177]/ /:session_name}')
                    printf_ui ' 关闭会话 %s 及其全部窗口，影响所有连接？[y/N] ' "$name"
                else
                    name=$(tmux display-message -p -t "$sid:$wid" $'#{s/[\001-\037\177]/ /:window_name}')
                    printf_ui ' 关闭窗口 %s，影响所有连接？[y/N] ' "$name"
                fi
                printf '\033[0m'
                answer=''; read_ui_key && answer=$PIMUX_KEY
                [[ $answer == y ]] || continue
                manager_close "$server_pid" "$sid" "$wid" "$pane" || error=$(tr_ui '目标已改变，请重新选择。')
                ;;
        esac
    done
)
