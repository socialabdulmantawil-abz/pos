"use client";

import { ReactNode, useCallback, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import styles from "./data-table.module.css";

export type TableColumn<T> = {
  key: string;
  label: string;
  render: (row: T) => ReactNode;
  align?: "left" | "right";
  value?: (row: T) => string;
  sortable?: boolean;
  filterable?: boolean;
  sticky?: boolean;
  width?: number;
};

export type ActionIcon =
  | "view"
  | "edit"
  | "copy"
  | "toggle"
  | "more"
  | "export"
  | "print";

export type TableAction = {
  label: string;
  icon: ActionIcon;
  onClick: () => void;
  tone?: "default" | "danger" | "success";
  disabled?: boolean;
};

type DataTableProps<T> = {
  columns: TableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  actions?: (row: T) => TableAction[];
  pageSize?: number;
  searchPlaceholder?: string;
  title?: string;
  headerAction?: ReactNode;
};

function ActionGlyph({ name }: { name: ActionIcon }) {
  const paths: Record<ActionIcon, ReactNode> = {
    view: (
      <>
        <path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z" />
        <circle cx="12" cy="12" r="2.5" />
      </>
    ),
    edit: (
      <>
        <path d="M4 20h4l10-10-4-4L4 16v4Z" />
        <path d="m13.5 5.5 4 4" />
      </>
    ),
    copy: (
      <>
        <rect x="8" y="8" width="12" height="12" rx="2" />
        <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
      </>
    ),
    toggle: (
      <>
        <path d="M12 3v9" />
        <path d="M7.5 6.5a7 7 0 1 0 9 0" />
      </>
    ),
    more: <><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>,
    export: (
      <>
        <path d="M12 3v12" />
        <path d="m7 10 5 5 5-5" />
        <path d="M4 20h16" />
      </>
    ),
    print: (
      <>
        <path d="M7 8V3h10v5" />
        <rect x="4" y="8" width="16" height="9" rx="2" />
        <path d="M7 14h10v7H7z" />
      </>
    ),
  };

  return (
    <svg
      aria-hidden="true"
      fill="none"
      height={15}
      viewBox="0 0 24 24"
      width={15}
    >
      <g
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.8"
      >
        {paths[name]}
      </g>
    </svg>
  );
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  actions,
  pageSize = 25,
  searchPlaceholder = "Search this table…",
  title,
  headerAction,
}: DataTableProps<T>) {
  const [page, setPage] = useState(1);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: string; direction: "asc" | "desc" } | null>(null);
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [openFilter, setOpenFilter] = useState<string | null>(null);
  const [openActions, setOpenActions] = useState<{ key: string; top: number; right: number } | null>(null);
  const stickyOffsets = useMemo(() => {
    return columns.reduce<{ offset: number; values: Record<string, number> }>((result, column) => ({
      offset: result.offset + (column.sticky ? column.width ?? 180 : 0),
      values: { ...result.values, [column.key]: result.offset },
    }), { offset: 0, values: {} }).values;
  }, [columns]);
  const getValue = useCallback((column: TableColumn<T>, row: T) => column.value?.(row) ?? String(column.render(row) ?? ""), []);
  const filteredRows = useMemo(() => {
    let result = rows.filter((row) => {
      const matchesQuery = !query.trim() || columns.some((column) => getValue(column, row).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
      return matchesQuery && columns.every((column) => !filters[column.key] || getValue(column, row) === filters[column.key]);
    });
    if (sort) {
      const column = columns.find((item) => item.key === sort.key);
      if (column) result = [...result].sort((a, b) => getValue(column, a).localeCompare(getValue(column, b), undefined, { numeric: true, sensitivity: "base" }) * (sort.direction === "asc" ? 1 : -1));
    }
    return result;
  }, [rows, columns, query, filters, sort, getValue]);
  const totalPages = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const startIndex = (currentPage - 1) * pageSize;
  const endIndex = Math.min(startIndex + pageSize, filteredRows.length);
  const pageRows = filteredRows.slice(startIndex, endIndex);
  const actionRow = openActions ? pageRows.find((row) => rowKey(row) === openActions.key) : undefined;

  const changeQuery = (value: string) => { setQuery(value); setPage(1); };
  const changeFilter = (key: string, value: string) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setPage(1);
  };

  return (
    <div className={styles.wrapper}>
      {title && <div className={styles.tableHeading}>
        <h2>{title}</h2>
        <div className={styles.toolbar}>
        <label className={styles.searchBox}>
          <span aria-hidden="true">⌕</span>
          <input aria-label="Search table" onChange={(event) => changeQuery(event.target.value)} placeholder={searchPlaceholder} type="search" value={query} />
        </label>
        </div>
        <div className={styles.headingMeta}>
          {headerAction}
          <span className={styles.recordCount}>{filteredRows.length} records</span>
        </div>
      </div>}
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              {columns.map((column) => (
                <th
                  className={
                    [column.align === "right" ? styles.alignRight : "", column.sticky ? styles.stickyHeader : ""].filter(Boolean).join(" ") || undefined
                  }
                  key={column.key}
                  style={{ width: column.width, minWidth: column.width, left: column.sticky ? stickyOffsets[column.key] : undefined }}
                >
                  <span className={styles.headerControls}>
                    {column.label}
                    {column.sortable && <button aria-label={`Sort by ${column.label}`} className={`${styles.headerButton} ${sort?.key === column.key ? styles.headerButtonActive : ""}`} onClick={() => { setSort((current) => current?.key === column.key ? { key: column.key, direction: current.direction === "asc" ? "desc" : "asc" } : { key: column.key, direction: "asc" }); setPage(1); }} title={sort?.key === column.key ? `Sorted ${sort.direction === "asc" ? "ascending" : "descending"}` : `Sort by ${column.label}`} type="button">↕</button>}
                    {column.filterable && <span className={styles.filterWrap}>
                      <button aria-expanded={openFilter === column.key} aria-label={`Filter ${column.label}`} className={`${styles.headerButton} ${filters[column.key] ? styles.headerButtonActive : ""}`} onClick={() => setOpenFilter((current) => current === column.key ? null : column.key)} title={`Filter ${column.label}`} type="button">▽</button>
                      {openFilter === column.key && <div className={styles.filterMenu}>
                        <strong>{column.label}</strong>
                        <button className={styles.filterOption} onClick={() => { changeFilter(column.key, ""); setOpenFilter(null); }} type="button">All values</button>
                        {Array.from(new Set(rows.map((row) => getValue(column, row)))).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" })).map((value) => <button aria-pressed={filters[column.key] === value} className={styles.filterOption} key={value} onClick={() => { changeFilter(column.key, value); setOpenFilter(null); }} type="button">{value || "(blank)"}</button>)}
                      </div>}
                    </span>}
                  </span>
                </th>
              ))}
              {actions && (
                <th className={`${styles.actionsHeader} ${styles.alignRight}`}>
                  Actions
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {pageRows.map((row) => (
              <tr key={rowKey(row)}>
                {columns.map((column) => (
                  <td
                    className={
                      [column.align === "right" ? styles.alignRight : "", column.sticky ? styles.stickyCell : ""].filter(Boolean).join(" ") || undefined
                    }
                    key={column.key}
                    style={{ width: column.width, minWidth: column.width, left: column.sticky ? stickyOffsets[column.key] : undefined }}
                  >
                    {column.render(row)}
                  </td>
                ))}
                {actions && (
                  <td className={`${styles.actionsCell} ${styles.alignRight}`}>
                    <div className={styles.actionCellContent}>
                      <button
                        aria-controls={`action-menu-${rowKey(row)}`}
                        aria-expanded={openActions?.key === rowKey(row)}
                        aria-label={`${openActions?.key === rowKey(row) ? "Hide" : "Show"} actions for ${rowKey(row)}`}
                        className={styles.actionButton}
                        onClick={(event) => {
                          if (openActions?.key === rowKey(row)) {
                            setOpenActions(null);
                            return;
                          }
                          const rect = event.currentTarget.getBoundingClientRect();
                          const estimatedHeight = actions(row).length * 40 + 18;
                          const belowTop = rect.bottom + 8;
                          setOpenActions({
                            key: rowKey(row),
                            top: window.innerHeight - belowTop < estimatedHeight ? Math.max(8, rect.top - estimatedHeight - 8) : belowTop,
                            right: Math.max(8, window.innerWidth - rect.right),
                          });
                        }}
                        title={openActions?.key === rowKey(row) ? "Hide actions" : "Show actions"}
                        type="button"
                      >
                        <ActionGlyph name="more" />
                      </button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
            {pageRows.length === 0 && <tr><td className={styles.emptyState} colSpan={columns.length + (actions ? 1 : 0)}>No matching records.</td></tr>}
          </tbody>
        </table>
      </div>

      {openActions && actionRow && createPortal(
        <>
          <button aria-label="Close actions menu" className={styles.actionMenuBackdrop} onClick={() => setOpenActions(null)} tabIndex={-1} type="button" />
          <div className={styles.actionGroup} id={`action-menu-${openActions.key}`} role="group" aria-label={`Actions for ${openActions.key}`} style={{ top: openActions.top, right: openActions.right }}>
            {actions?.(actionRow).map((action) => (
              <button
                aria-label={action.label}
                className={`${styles.actionMenuButton} ${action.tone && action.tone !== "default" ? styles[action.tone] : ""}`}
                disabled={action.disabled}
                key={action.label}
                onClick={() => { action.onClick(); setOpenActions(null); }}
                title={action.label}
                type="button"
              >
                <ActionGlyph name={action.icon} />
                <span>{action.label}</span>
              </button>
            ))}
          </div>
        </>,
        document.body,
      )}

      <div className={styles.pagination}>
        <span className={styles.pageInfo}>
          Showing {filteredRows.length === 0 ? 0 : startIndex + 1}–{endIndex} of{" "}
          {filteredRows.length} records · {pageSize} per page
        </span>
        <div className={styles.pager}>
          <button
            disabled={currentPage <= 1}
            onClick={() => setPage(Math.max(1, currentPage - 1))}
            type="button"
          >
            Previous
          </button>
          {Array.from({ length: totalPages }, (_, index) => index + 1)
            .filter((pageNumber) =>
              totalPages <= 7 ||
              pageNumber === 1 ||
              pageNumber === totalPages ||
              Math.abs(pageNumber - currentPage) <= 1,
            ).map(
            (pageNumber) => (
              <button
                aria-current={pageNumber === currentPage ? "page" : undefined}
                className={
                  pageNumber === currentPage ? styles.activePage : undefined
                }
                key={pageNumber}
                onClick={() => setPage(pageNumber)}
                type="button"
              >
                {pageNumber}
              </button>
            ),
          )}
          <button
            disabled={currentPage >= totalPages}
            onClick={() => setPage(Math.min(totalPages, currentPage + 1))}
            type="button"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
