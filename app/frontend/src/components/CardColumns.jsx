import { Children, useLayoutEffect, useRef, useState } from 'react';
import Box from '@mui/material/Box';

export function CardColumns({ children, minWidth = 340, sx }) {
  const ref = useRef(null);
  const cards = Children.toArray(children);
  const [count, setCount] = useState(1);
  useLayoutEffect(() => {
    const element = ref.current;
    const measure = () => {
      const gap = parseFloat(getComputedStyle(element).columnGap) || 0;
      setCount(Math.max(1, Math.min(cards.length, Math.floor((element.clientWidth + gap) / (minWidth + gap)))));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [cards.length, minWidth]);
  return (
    <Box ref={ref} sx={{ display: 'grid', gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))`, gap: 1.5, ...sx }}>
      {Array.from({ length: count }, (_, column) => (
        <Box key={column} sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, minWidth: 0 }}>
          {cards.filter((_, index) => index % count === column)}
        </Box>
      ))}
    </Box>
  );
}
