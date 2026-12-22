import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { getCatalogTabs } from "../api/catalog";

/** One page of the public tab library — the landing search and the song count. */
export function useCatalog(q = "", limit = 8) {
  return useQuery({
    queryKey: ["catalog", q, limit],
    queryFn: () => getCatalogTabs({ q, limit, offset: 0 }),
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}

const PAGE = 40;

/** The whole library, a page at a time — the "Everything" view. */
export function useCatalogPages(q: string) {
  return useInfiniteQuery({
    queryKey: ["catalog-pages", q],
    queryFn: ({ pageParam }) => getCatalogTabs({ q, limit: PAGE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total && last.items.length > 0 ? loaded : undefined;
    },
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}
