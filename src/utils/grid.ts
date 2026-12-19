const MIN_CARD_WIDTH = 160;
const CARD_TEXT_HEIGHT = 124;
export const CARD_GAP = 14;

export interface GridLayout {
  columns: number;
  /** 含下方间距的行高 */
  rowHeight: number;
}

/** 按容器宽度计算每行几张卡片；图片是正方形，所以行高跟着卡片宽度变。 */
export function getGridLayout(width: number): GridLayout {
  const columns = Math.max(1, Math.floor((width + CARD_GAP) / (MIN_CARD_WIDTH + CARD_GAP)));
  const cardWidth = (width - CARD_GAP * (columns - 1)) / columns;
  return { columns, rowHeight: Math.ceil(cardWidth) + CARD_TEXT_HEIGHT + CARD_GAP };
}
