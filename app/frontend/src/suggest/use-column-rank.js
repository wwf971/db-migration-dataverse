// The columns of a target table a source column most likely corresponds to (doc/dmt_impl_suggest.md#columns),
// asked of the backend once per column while a form is open: [{ logical, name, type, score, reasonList }],
// the likeliest first; none while it is read, or when it cannot be told.
//   useColumnRank({ plan, source: { param, table }, column, target: { param, table } })
import { useEffect, useState } from 'react';
import { store } from '../store.js';

export function useColumnRank({ plan, source, column, target }) {
  const [rankList, setRankList] = useState([]);
  useEffect(() => {
    setRankList([]);
    if (!plan || !source?.table || !target?.table || !column) return undefined;
    let isLive = true;
    store.call('suggest/column/rank', { source: { plan, param: source.param }, sourceTable: source.table, column, target: { plan, param: target.param }, targetTable: target.table, limit: 8 })
      .then((out) => { if (isLive) setRankList(out.candidateList ?? []); }).catch(() => {});
    return () => { isLive = false; };
  }, [plan, source?.param, source?.table, column, target?.param, target?.table]);
  return rankList;
}
