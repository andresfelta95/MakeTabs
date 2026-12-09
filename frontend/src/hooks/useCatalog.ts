import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getCatalogChiptunes, getCatalogTabs } from "../api/catalog";
import type { CatalogPage, FolderItemType, LibraryCardJob } from "../types";

const fetchPage = (
  kind: FolderItemType,
  q: string,
  limit: number,
  offset: number
): Promise<CatalogPage<LibraryCardJob>> =>
  kind === "tab" ? getCatalogTabs({ q, limit, offset }) : getCatalogChiptunes({ q, limit, offset });

/** One page of the public catalog — the landing search and the format counts. */
export function useCatalog(kind: FolderItemType, q = "", limit = 8, enabled = true) {
  return useQuery({
    queryKey: ["catalog", kind, q, limit],
    queryFn: () => fetchPage(kind, q, limit, 0),
    enabled,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}

const PAGE = 40;

/** The whole catalog, a page at a time — the library's "Everything" view. */
export function useCatalogPages(kind: FolderItemType, q: string) {
  return useInfiniteQuery({
    queryKey: ["catalog-pages", kind, q],
    queryFn: ({ pageParam }) => fetchPage(kind, q, PAGE, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total && last.items.length > 0 ? loaded : undefined;
    },
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}
