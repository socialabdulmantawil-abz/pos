"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import styles from "./global-search.module.css";

type SearchItem = {
  label: string;
  description: string;
  category:
    | "Sales"
    | "Inventory"
    | "Products"
    | "Employees"
    | "Reports"
    | "Branches";
  keywords: string;
  href: string;
};

const searchItems: SearchItem[] = [
  {
    label: "Today's sales",
    description: "₱28,450 · 184 transactions",
    category: "Sales",
    keywords: "today sales revenue transactions",
    href: "#sales-overview",
  },
  {
    label: "Sales overview",
    description: "Weekly performance and totals",
    category: "Sales",
    keywords: "sales overview performance chart",
    href: "#sales-overview",
  },
  {
    label: "Stock alerts",
    description: "12 products need attention",
    category: "Inventory",
    keywords: "stock alerts low urgent inventory",
    href: "#stock-alerts",
  },
  {
    label: "Lucky Me Pancit Canton",
    description: "Only 3 pcs remaining",
    category: "Inventory",
    keywords: "lucky me pancit canton stock product",
    href: "#stock-alerts",
  },
  {
    label: "Product catalog",
    description: "Browse and manage products",
    category: "Products",
    keywords: "product catalog items goods",
    href: "#products",
  },
  {
    label: "Add product",
    description: "Create a new catalog item",
    category: "Products",
    keywords: "add create product item",
    href: "#products",
  },
  {
    label: "Anna Mercado",
    description: "Manager · Main Branch",
    category: "Employees",
    keywords: "anna mercado manager employee",
    href: "#employees",
  },
  {
    label: "Employee directory",
    description: "View manager and staff records",
    category: "Employees",
    keywords: "employees staff directory manager",
    href: "#employees",
  },
  {
    label: "Sales report",
    description: "Daily and weekly sales performance",
    category: "Reports",
    keywords: "sales report revenue performance",
    href: "#reports",
  },
  {
    label: "Inventory report",
    description: "Stock levels and movement history",
    category: "Reports",
    keywords: "inventory report stock movement",
    href: "#reports",
  },
  {
    label: "Main Branch",
    description: "Current branch",
    category: "Branches",
    keywords: "main branch current store",
    href: "#branches",
  },
];

const categoryOrder: SearchItem["category"][] = [
  "Sales",
  "Inventory",
  "Products",
  "Employees",
  "Reports",
  "Branches",
];

function SearchIcon() {
  return (
    <svg aria-hidden="true" fill="none" height="18" viewBox="0 0 24 24" width="18">
      <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="1.8" />
      <path
        d="m16.5 16.5 4 4"
        stroke="currentColor"
        strokeLinecap="round"
        strokeWidth="1.8"
      />
    </svg>
  );
}

export default function GlobalSearch() {
  const [query, setQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listboxId = useId();

  const filteredItems = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();

    if (!normalizedQuery) {
      return searchItems.slice(0, 6);
    }

    return searchItems.filter((item) =>
      `${item.label} ${item.description} ${item.category} ${item.keywords}`
        .toLowerCase()
        .includes(normalizedQuery),
    );
  }, [query]);

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }

    function handleShortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        inputRef.current?.focus();
        setIsOpen(true);
      }

      if (event.key === "Escape") {
        setIsOpen(false);
        inputRef.current?.blur();
      }
    }

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleShortcut);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleShortcut);
    };
  }, []);

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (!isOpen && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      setIsOpen(true);
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) =>
        filteredItems.length ? (current + 1) % filteredItems.length : 0,
      );
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) =>
        filteredItems.length
          ? (current - 1 + filteredItems.length) % filteredItems.length
          : 0,
      );
    }

    if (event.key === "Enter" && filteredItems[activeIndex]) {
      event.preventDefault();
      window.location.href = filteredItems[activeIndex].href;
    }
  }

  return (
    <div className={styles.root} ref={rootRef}>
      <div className={styles.searchBox}>
        <SearchIcon />
        <input
          aria-autocomplete="list"
          aria-controls={listboxId}
          aria-expanded={isOpen}
          aria-label="Global search"
          onChange={(event) => {
            setQuery(event.target.value);
            setActiveIndex(0);
            setIsOpen(true);
          }}
          onFocus={() => setIsOpen(true)}
          onKeyDown={handleKeyDown}
          placeholder="Search sales, inventory, products…"
          ref={inputRef}
          role="combobox"
          value={query}
        />
        <kbd>Ctrl K</kbd>
      </div>

      {isOpen && (
        <div className={styles.popover}>
          <div className={styles.popoverHeader}>
            <span>{query ? "Search results" : "Quick access"}</span>
            <small>{filteredItems.length} found</small>
          </div>

          {filteredItems.length ? (
            <div className={styles.results} id={listboxId} role="listbox">
              {categoryOrder.map((category) => {
                const categoryItems = filteredItems.filter(
                  (item) => item.category === category,
                );

                if (!categoryItems.length) {
                  return null;
                }

                return (
                  <div className={styles.group} key={category}>
                    <p>{category}</p>
                    {categoryItems.map((item) => {
                      const itemIndex = filteredItems.indexOf(item);
                      return (
                        <a
                          aria-selected={activeIndex === itemIndex}
                          className={
                            activeIndex === itemIndex ? styles.active : ""
                          }
                          href={item.href}
                          key={`${item.category}-${item.label}`}
                          onMouseEnter={() => setActiveIndex(itemIndex)}
                          role="option"
                        >
                          <span className={styles.resultIcon}>
                            {item.category.slice(0, 1)}
                          </span>
                          <span className={styles.resultText}>
                            <strong>{item.label}</strong>
                            <small>{item.description}</small>
                          </span>
                          <span className={styles.categoryTag}>
                            {item.category}
                          </span>
                        </a>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className={styles.empty}>
              <strong>No results for “{query}”</strong>
              <span>Try a sales, inventory, product, employee, report, or branch name.</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
