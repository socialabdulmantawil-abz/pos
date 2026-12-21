"use client";

import { useEffect, useMemo, useState } from "react";
import styles from "./sidebar-date-time.module.css";

const weekDays = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function startOfMonth(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), 1);
}

function monthLabel(date: Date) {
  return new Intl.DateTimeFormat("en-US", {
    month: "long",
    year: "numeric",
  }).format(date);
}

function dateLabel(date: Date) {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(date);
}

function timeLabel(date: Date) {
  return new Intl.DateTimeFormat("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

function calendarDays(month: Date) {
  const firstWeekday = month.getDay();
  const daysInMonth = new Date(
    month.getFullYear(),
    month.getMonth() + 1,
    0,
  ).getDate();

  return Array.from({ length: 42 }, (_, index) => {
    const day = index - firstWeekday + 1;
    return day > 0 && day <= daysInMonth ? day : null;
  });
}

function Chevron({ direction }: { direction: "left" | "right" }) {
  return (
    <svg aria-hidden="true" fill="none" height="14" viewBox="0 0 24 24" width="14">
      <path
        d={direction === "left" ? "m15 18-6-6 6-6" : "m9 18 6-6-6-6"}
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="2"
      />
    </svg>
  );
}

export default function SidebarDateTime() {
  const [now, setNow] = useState<Date | null>(null);
  const [visibleMonth, setVisibleMonth] = useState<Date | null>(null);
  const [isCalendarOpen, setIsCalendarOpen] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const current = new Date();
      setNow(current);
      setVisibleMonth(startOfMonth(current));
    }, 0);

    const interval = window.setInterval(() => setNow(new Date()), 1000);

    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
    };
  }, []);

  const days = useMemo(
    () => (visibleMonth ? calendarDays(visibleMonth) : []),
    [visibleMonth],
  );

  function changeMonth(offset: number) {
    setVisibleMonth((month) =>
      month
        ? new Date(month.getFullYear(), month.getMonth() + offset, 1)
        : null,
    );
  }

  function returnToToday() {
    if (now) {
      setVisibleMonth(startOfMonth(now));
    }
  }

  if (!now || !visibleMonth) {
    return (
      <div className={styles.panel} aria-label="Date and time settings">
        <div className={styles.loading}>Loading date and time…</div>
      </div>
    );
  }

  const isCurrentMonth =
    now.getFullYear() === visibleMonth.getFullYear() &&
    now.getMonth() === visibleMonth.getMonth();

  return (
    <section className={styles.panel} aria-label="Date and time settings">
      <div className={styles.heading}>
        <span className={styles.headingIcon}>
          <svg aria-hidden="true" fill="none" height="16" viewBox="0 0 24 24" width="16">
            <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.8" />
            <path d="M12 7v5l3 2" stroke="currentColor" strokeLinecap="round" strokeWidth="1.8" />
          </svg>
        </span>
        <span>
          <strong>Date & time</strong>
          <small>Daily transaction settings</small>
        </span>
      </div>

      <div className={styles.clock}>
        <time dateTime={now.toISOString()}>{timeLabel(now)}</time>
        <span>{dateLabel(now)}</span>
      </div>

      <button
        aria-expanded={isCalendarOpen}
        className={styles.toggleCalendar}
        onClick={() => setIsCalendarOpen((open) => !open)}
        type="button"
      >
        <span>{isCalendarOpen ? "Hide calendar" : "Show calendar"}</span>
        <svg
          aria-hidden="true"
          className={isCalendarOpen ? styles.toggleIconOpen : ""}
          fill="none"
          height="14"
          viewBox="0 0 24 24"
          width="14"
        >
          <path d="m6 9 6 6 6-6" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
        </svg>
      </button>

      <div
        className={`${styles.calendar} ${
          isCalendarOpen ? styles.calendarOpen : styles.calendarClosed
        }`}
        hidden={!isCalendarOpen}
      >
        <div className={styles.calendarHeader}>
          <button
            aria-label="Previous month"
            onClick={() => changeMonth(-1)}
            type="button"
          >
            <Chevron direction="left" />
          </button>
          <button
            className={styles.monthButton}
            onClick={returnToToday}
            title="Return to current month"
            type="button"
          >
            {monthLabel(visibleMonth)}
          </button>
          <button
            aria-label="Next month"
            onClick={() => changeMonth(1)}
            type="button"
          >
            <Chevron direction="right" />
          </button>
        </div>

        <div className={styles.weekDays}>
          {weekDays.map((day) => (
            <span key={day}>{day}</span>
          ))}
        </div>

        <div className={styles.days}>
          {days.map((day, index) => {
            const isToday =
              isCurrentMonth && day !== null && day === now.getDate();

            return (
              <span
                className={isToday ? styles.today : ""}
                key={`${day ?? "blank"}-${index}`}
              >
                {day ?? ""}
              </span>
            );
          })}
        </div>
      </div>
    </section>
  );
}
