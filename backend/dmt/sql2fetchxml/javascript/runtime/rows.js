// Rows as the steps of the batch pass them on: a row, and what a step does with a list of rows
// (join, group, sort) the way SQL does it. Written once for every batch made by tsql2javascript:
// what is particular to this batch is in batch.js. Nothing here needs Node.js.
import { Sql } from './sql.js';

/**
 * One row: the values of its columns by name (the case of a name does not matter).
 * A column the row does not have is NULL, as a column of Dataverse that is empty is not answered.
 * A row is not changed once a step has answered it: steps share rows.
 */
export class Row {
  constructor() {
    this.valueByName = new Map();
  }

  /** A row of the columns of an object: { "name": value, ... } */
  static of(object) {
    const row = new Row();
    for (const [name, value] of Object.entries(object)) row.set(name, value);
    return row;
  }

  get(name) {
    const value = this.valueByName.get(name.toLowerCase());
    return value === undefined ? null : value;
  }

  set(name, value) {
    this.valueByName.set(name.toLowerCase(), value === undefined ? null : value);
    return this;
  }

  pairs() {
    return this.valueByName.entries();
  }
}

/** A column of the result: its name in the statement, and what a comment beside it calls it. */
export class Column {
  constructor(name, label) {
    this.name = name;
    this.label = label;
  }
}

export const JoinKind = Object.freeze({ Inner: 'inner', Left: 'left', Cross: 'cross' });

/** What a window function numbers the rows of a partition by. */
export const WindowKind = Object.freeze({
  /** ROW_NUMBER: 1, 2, 3 ... whatever the rows hold. */
  RowNumber: 'row_number',
  /** RANK: rows equal in the order have the same number, and the numbers after them are skipped (1, 1, 3). */
  Rank: 'rank',
  /** DENSE_RANK: rows equal in the order have the same number, and none is skipped (1, 1, 2). */
  DenseRank: 'dense_rank',
});

/** The rows of one group of GROUP BY. first: one of them, for what is the same in all (what is grouped by). */
export class RowGroup {
  constructor(first) {
    this.first = first;
    this.rows = [];
  }
}

/** A column ORDER BY sorts by. */
export class OrderKey {
  constructor(column, isDescending) {
    this.column = column;
    this.isDescending = isDescending;
  }
}

/** A value ORDER BY of OVER sorts by. */
export class WindowOrder {
  constructor(value, isDescending) {
    this.value = value;
    this.isDescending = isDescending;
  }
}

const NONE = [];

export const Rows = {
  /** The same rows, each column named prefix + name: the rows of a query in FROM, under its alias. */
  prefix(rows, prefix) {
    return rows.map((row) => merge(null, row, prefix));
  },

  /** The rows that pass a test, in their order. */
  where(rows, test) {
    return rows.filter((row) => test(row));
  },

  /**
   * JOIN: each row of the left side with each row of the right side that has the same key and
   * passes the test. A key holding NULL equals nothing, as in SQL. Left: a row of the left side
   * that finds none is kept, the columns of the right side NULL.
   * leftKey, rightKey: null when ON names no equal values (every pair of rows is tested).
   * on: the rest of ON, tested on the joined row; null when there is none.
   */
  join(left, right, rightPrefix, kind, leftKey, rightKey, on) {
    const rightByKey = leftKey && rightKey ? byKey(right, rightKey) : null;
    const result = [];
    for (const leftRow of left) {
      let candidates = right;
      if (rightByKey) {
        const key = Sql.keyText(leftKey(leftRow), false);
        candidates = key === null ? NONE : rightByKey.get(key) ?? NONE;
      }
      let isMatched = false;
      for (const rightRow of candidates) {
        const merged = merge(leftRow, rightRow, rightPrefix);
        if (on && !on(merged)) continue;
        isMatched = true;
        result.push(merged);
      }
      // the columns of the right side are missing from the row: NULL
      if (!isMatched && kind === JoinKind.Left) result.push(leftRow);
    }
    return result;
  },

  /** GROUP BY: the rows that have the same key, in the order their first row comes. NULL keys are one group. */
  group(rows, key) {
    const groups = [];
    const groupByKey = new Map();
    for (const row of rows) {
      const text = Sql.keyText(key(row), true);
      let group = groupByKey.get(text);
      if (!group) {
        group = new RowGroup(row);
        groupByKey.set(text, group);
        groups.push(group);
      }
      group.rows.push(row);
    }
    return groups;
  },

  /** Aggregates without GROUP BY: every row is one group, which is there even when there is no row. */
  groupAll(rows) {
    const group = new RowGroup(rows.length > 0 ? rows[0] : new Row());
    group.rows.push(...rows);
    return [group];
  },

  /**
   * EXISTS (SELECT ... WHERE its column = a column of the row AND ...), and value IN (SELECT ...):
   * the same rows in the same order, each with one more column holding what the test answers for
   * it, which the step after this one reads.
   *   EXISTS   true when a row of the other side has the same key and passes the test, else false
   *   IN       (value and otherValue given) true when such a row holds the value; unknown (null)
   *            when none does and the value, or what one of them holds, is NULL; else false
   * key, otherKey: null when the query names no equal values (every row of the other side is tested).
   * on: the rest of what the query tests of the row, on the row joined with a row of the other
   * side (its columns called otherPrefix + name); null when there is none.
   */
  exists(rows, other, column, otherPrefix, key, otherKey, on, value = null, otherValue = null) {
    const otherByKey = key && otherKey ? byKey(other, otherKey) : null;
    return rows.map((row) => {
      let candidates = other;
      if (otherByKey) {
        const text = Sql.keyText(key(row), false);
        candidates = text === null ? NONE : otherByKey.get(text) ?? NONE;
      }
      let answer = false;
      const wanted = value ? value(row) : null;
      for (const otherRow of candidates) {
        if (on && !on(merge(row, otherRow, otherPrefix))) continue;
        const equal = value ? Sql.eq(wanted, otherValue(otherRow)) : true;
        if (equal === true) {
          answer = true;
          break;
        }
        if (equal === null) answer = null;
      }
      return merge(null, row, '').set(column, answer);
    });
  },

  /**
   * CROSS APPLY STRING_SPLIT(text, separator): each row once per part of its text, with one more
   * column holding the part. An empty text is one empty part, as in SQL Server. A row whose text
   * (or the separator) is NULL has no part: it is left out, or kept with the column NULL (isOuter:
   * OUTER APPLY).
   */
  split(rows, column, text, separator, isOuter) {
    const result = [];
    const by = separator == null ? null : Sql.toText(separator);
    for (const row of rows) {
      const value = text(row);
      if (value == null || by === null) {
        if (isOuter) result.push(row);
        continue;
      }
      for (const part of Sql.toText(value).split(by)) result.push(merge(null, row, '').set(column, part));
    }
    return result;
  },

  /**
   * ROW_NUMBER(), RANK(), DENSE_RANK() OVER (PARTITION BY ... ORDER BY ...): the same rows in the
   * same order, each with one more column holding its number among the rows of its partition, in
   * the order named. NULL comes first, as in SQL Server; rows equal in the order are numbered in
   * the order they come in (ROW_NUMBER), SQL Server promising none.
   * partition: null when OVER names none (every row is of one partition).
   */
  number(rows, column, kind, partition, ...order) {
    const numbers = new Array(rows.length).fill(0);
    for (const members of partitions(rows, partition)) {
      const values = members.map((index) => order.map((one) => one.value(rows[index])));
      const compare = (a, b) => {
        for (let at = 0; at < order.length; at += 1) {
          const compared = Sql.compareForOrder(values[a][at], values[b][at]);
          if (compared !== 0) return order[at].isDescending ? -compared : compared;
        }
        return 0;
      };
      const sorted = members.map((_, index) => index).sort((a, b) => compare(a, b) || a - b);
      let rank = 0;
      let dense = 0;
      sorted.forEach((at, index) => {
        if (index === 0 || compare(sorted[index - 1], at) !== 0) {
          rank = index + 1;
          dense += 1;
        }
        numbers[members[at]] = kind === WindowKind.RowNumber ? index + 1 : kind === WindowKind.Rank ? rank : dense;
      });
    }
    return rows.map((row, index) => merge(null, row, '').set(column, numbers[index]));
  },

  /**
   * An aggregate OVER (PARTITION BY ...): the same rows in the same order, each with one more
   * column holding what the aggregate answers over the rows of its partition.
   */
  over(rows, column, partition, value) {
    const values = new Array(rows.length).fill(null);
    for (const members of partitions(rows, partition)) {
      const group = new RowGroup(rows[members[0]]);
      for (const index of members) group.rows.push(rows[index]);
      const one = value(group);
      for (const index of members) values[index] = one;
    }
    return rows.map((row, index) => merge(null, row, '').set(column, values[index]));
  },

  /** DISTINCT: the first of the rows that have the same values in these columns. */
  distinct(rows, ...columns) {
    const seen = new Set();
    return rows.filter((row) => {
      const key = Sql.keyText(columns.map((column) => row.get(column)), true);
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  },

  /** ORDER BY: NULL comes first, as in SQL Server; rows that are equal keep their order. */
  orderBy(rows, ...keys) {
    const order = rows.map((_, index) => index);
    order.sort((a, b) => {
      for (const key of keys) {
        const compared = Sql.compareForOrder(rows[a].get(key.column), rows[b].get(key.column));
        if (compared !== 0) return key.isDescending ? -compared : compared;
      }
      return a - b;
    });
    return order.map((index) => rows[index]);
  },

  /** TOP: the first rows. */
  top(rows, count) {
    const limit = count == null ? 0 : Sql.toInt(count);
    return limit >= rows.length ? rows : rows.slice(0, Math.max(0, limit));
  },

  /** The different values of a key in the rows, NULL left out: what a read by key asks for. */
  keys(rows, key) {
    const result = [];
    const seen = new Set();
    for (const row of rows) {
      const value = key(row);
      if (value == null) continue;
      const text = Sql.keyText([value], false);
      if (!seen.has(text)) {
        seen.add(text);
        result.push(value);
      }
    }
    return result;
  },
};

// the rows by the text of their key; a key holding NULL is of no row
function byKey(rows, key) {
  const out = new Map();
  for (const row of rows) {
    const text = Sql.keyText(key(row), false);
    if (text === null) continue;
    if (!out.has(text)) out.set(text, []);
    out.get(text).push(row);
  }
  return out;
}

// The places of the rows of each partition, in the order the rows come in. NULL is a value like another.
function partitions(rows, partition) {
  const list = [];
  const byText = new Map();
  rows.forEach((row, index) => {
    const text = partition ? Sql.keyText(partition(row), true) : '';
    if (!byText.has(text)) {
      byText.set(text, []);
      list.push(byText.get(text));
    }
    byText.get(text).push(index);
  });
  return list;
}

function merge(left, right, rightPrefix) {
  const merged = new Row();
  if (left) for (const [name, value] of left.pairs()) merged.valueByName.set(name, value);
  for (const [name, value] of right.pairs()) merged.set(rightPrefix + name, value);
  return merged;
}
