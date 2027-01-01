import type { CSSProperties } from "react";
import { Card, Skeleton } from "antd";

interface SkeletonCardGridProps {
  /** Class of the page's real grid, so placeholders sit in the same layout. */
  className?: string;
  count?: number;
  avatar?: boolean;
  cardStyle?: CSSProperties;
}

export function SkeletonCardGrid({
  className,
  count = 6,
  avatar = true,
  cardStyle,
}: SkeletonCardGridProps) {
  return (
    <div className={className} aria-busy="true">
      {Array.from({ length: count }, (_, i) => (
        <Card key={i} style={{ borderRadius: 16, ...cardStyle }}>
          <Skeleton active avatar={avatar} paragraph={{ rows: 2 }} />
        </Card>
      ))}
    </div>
  );
}

interface SkeletonRowsProps {
  count?: number;
  rows?: number;
}

export function SkeletonRows({ count = 5, rows = 1 }: SkeletonRowsProps) {
  return (
    <div aria-busy="true">
      {Array.from({ length: count }, (_, i) => (
        <Skeleton
          key={i}
          active
          title={false}
          paragraph={{ rows, width: "100%" }}
          style={{ marginBottom: 16 }}
        />
      ))}
    </div>
  );
}
