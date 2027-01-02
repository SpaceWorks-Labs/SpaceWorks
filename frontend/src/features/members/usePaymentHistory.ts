import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { memberRequest } from "../../lib/api";
import type { MemberPayment } from "./MemberPayments";
import { useStepBackPage } from "../../lib/useStepBackPage";

type PaymentPage = { count?: number; next: string | null; previous: string | null; results: MemberPayment[] };

export function usePaymentHistory(makerspaceId: number, key: readonly unknown[], enabled: boolean, request = memberRequest) {
  const [selection, setSelection] = useState({ makerspaceId, page: 1 });
  const page = selection.makerspaceId === makerspaceId ? selection.page : 1;
  const query = useQuery<PaymentPage>({ queryKey: [...key, makerspaceId, page], enabled, retry: false,
    placeholderData: (data, previousQuery) => previousQuery?.queryKey.at(-2) === makerspaceId ? data : undefined,
    queryFn: async ({ signal }) => {
      const data = await request<PaymentPage | MemberPayment[]>(`/member/makerspaces/${makerspaceId}/payments?page=${page}`, { signal });
      return Array.isArray(data) ? { count: undefined, next: null, previous: null, results: data } : data;
    } });
  const setPage = (next: number) => setSelection({ makerspaceId, page: next });
  useStepBackPage(query, page, setPage);
  return { ...query, pager: { page, setPage,
    count: query.data?.count, next: query.data?.next, disabled: query.isFetching } };
}
