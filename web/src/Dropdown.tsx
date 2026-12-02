import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react'

import { inputClass } from './components'

type Option<Value> = { value: Value; label: string }

function positionList(button: HTMLButtonElement, list: HTMLDivElement) {
  const anchor = button.getBoundingClientRect()
  const { clientHeight, clientWidth } = document.documentElement
  const width = Math.min(Math.max(anchor.width, 88), clientWidth - 16)
  const below = clientHeight - anchor.bottom - 12
  const above = anchor.top - 12
  const height = Math.min(list.scrollHeight + 2, 256)
  const flip = below < height && above > below

  Object.assign(list.style, {
    width: `${width}px`,
    left: `${Math.max(8, Math.min(anchor.left, clientWidth - width - 8))}px`,
    top: flip ? 'auto' : `${Math.max(8, anchor.bottom + 4)}px`,
    bottom: flip ? `${Math.max(8, clientHeight - anchor.top + 4)}px` : 'auto',
    maxHeight: `${Math.max(0, Math.min(flip ? above : below, 256))}px`,
  })
}

export function Dropdown<Value extends string | number>({
  id, 'aria-describedby': describedBy, value, options, onChange,
  disabled, placeholder, compact = false,
}: {
  id?: string
  'aria-describedby'?: string
  value: Value | undefined
  options: Option<Value>[]
  onChange: (value: Value) => void
  disabled?: boolean
  placeholder?: string
  compact?: boolean
}) {
  const listId = useId()
  const buttonId = id ?? `${listId}-control`
  const trigger = useRef<HTMLButtonElement>(null)
  const listbox = useRef<HTMLDivElement>(null)
  const search = useRef({ text: '', time: -Infinity })
  const [active, setActive] = useState<number | null>(null)
  const open = active !== null
  const selected = options.findIndex((option) => option.value === value)

  useEffect(() => {
    if (!open) return
    const button = trigger.current
    const list = listbox.current
    if (!button || !list) return
    const reposition = (event: Event) => {
      if (event.target === list) return
      const { top, bottom } = button.getBoundingClientRect()
      if (bottom <= 0 || top >= document.documentElement.clientHeight) list.hidePopover()
      else positionList(button, list)
    }
    window.addEventListener('resize', reposition)
    window.addEventListener('scroll', reposition, true)
    return () => {
      window.removeEventListener('resize', reposition)
      window.removeEventListener('scroll', reposition, true)
    }
  }, [open])

  useEffect(() => {
    const list = listbox.current
    const option = active === null ? null : list?.children[active]
    if (!list || !option) return
    const row = option.getBoundingClientRect()
    const bounds = list.getBoundingClientRect()
    if (row.top < bounds.top) list.scrollTop += row.top - bounds.top - 4
    if (row.bottom > bounds.bottom) list.scrollTop += row.bottom - bounds.bottom + 4
  }, [active])

  function moveTo(index: number) {
    const button = trigger.current
    const list = listbox.current
    if (!options.length || !button || !list) return
    if (!list.matches(':popover-open')) {
      list.showPopover()
      positionList(button, list)
    }
    setActive(index)
  }

  function close() {
    listbox.current?.hidePopover()
    setActive(null)
    search.current = { text: '', time: -Infinity }
  }

  function choose(index: number) {
    const option = options[index]
    close()
    if (option && option.value !== value) onChange(option.value)
  }

  function handleKey(event: KeyboardEvent<HTMLButtonElement>) {
    const initial = Math.max(0, selected)
    switch (event.key) {
      case 'ArrowDown':
      case 'ArrowUp':
        event.preventDefault()
        moveTo(active === null ? initial : Math.min(options.length - 1, Math.max(
          0, active + (event.key === 'ArrowDown' ? 1 : -1),
        )))
        return
      case 'Home':
      case 'End':
        event.preventDefault()
        moveTo(event.key === 'Home' ? 0 : options.length - 1)
        return
      case 'Enter':
      case ' ':
        event.preventDefault()
        if (active === null) moveTo(initial)
        else choose(active)
        return
      case 'Escape':
        if (open) {
          event.preventDefault()
          close()
        }
        return
      case 'Tab':
        if (active !== null) choose(active)
        return
    }

    if (event.key.length !== 1 || event.altKey || event.ctrlKey || event.metaKey) return
    event.preventDefault()
    const key = event.key.toLocaleLowerCase()
    const text = event.timeStamp - search.current.time < 600 ? search.current.text + key : key
    search.current = { text, time: event.timeStamp }
    const prefix = [...text].every((letter) => letter === key) ? key : text
    const start = (active ?? selected) + 1
    const match = [...options.slice(start), ...options.slice(0, start)].find(
      (option) => option.label.toLocaleLowerCase().startsWith(prefix),
    )
    if (match) moveTo(options.indexOf(match))
  }

  return (
    <>
      <button ref={trigger} id={buttonId} type="button" role="combobox"
        aria-controls={listId} aria-expanded={open} aria-describedby={describedBy}
        aria-activedescendant={open ? `${listId}-${active}` : undefined}
        disabled={disabled} className={`${inputClass} dropdown-trigger${compact ? ' dropdown-compact' : ''}`}
        onKeyDown={handleKey}
        onClick={(event) => {
          if (open) close()
          else {
            event.currentTarget.focus({ preventScroll: true })
            moveTo(Math.max(0, selected))
          }
        }}>
        <span title={options[selected]?.label} className={selected === -1 ? 'truncate text-muted' : 'truncate'}>
          {options[selected]?.label ?? placeholder}
        </span>
        <span className="dropdown-chevron" aria-hidden="true" />
      </button>
      <div ref={listbox} id={listId} popover="auto" role="listbox" aria-labelledby={buttonId}
        className="dropdown-list"
        onToggle={(event) => {
          if (event.newState === 'closed') {
            setActive(null)
            search.current = { text: '', time: -Infinity }
          }
        }}>
        {options.map((option, index) => (
          <div key={option.value} id={`${listId}-${index}`} role="option" aria-selected={index === selected}
            className="dropdown-option" data-active={index === active}
            onMouseDown={(event) => event.preventDefault()} onClick={() => choose(index)}>
            <span>{option.label}</span>
            {index === selected && <span className="dropdown-check" aria-hidden="true" />}
          </div>
        ))}
      </div>
    </>
  )
}
