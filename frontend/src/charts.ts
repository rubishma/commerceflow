import * as e from 'echarts/core'
import { PieChart, LineChart, BarChart } from 'echarts/charts'
import { TooltipComponent, GridComponent, LegendComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { Row } from './ui'
e.use([PieChart, LineChart, BarChart, TooltipComponent, GridComponent, LegendComponent, CanvasRenderer])
export function draw(el: HTMLElement, rows: Row[], series: string[][], pie: boolean, bar: boolean) {
  const chart = e.init(el)
  function resize() {
    const narrow = el.clientWidth < 350
    chart.resize()
    chart.setOption({
      animation: false,
      color: ['#117663', '#eca05b', '#63b5a0', '#78a1b2', '#265452', '#dcc16b', '#b4d6c8', '#b08f75'],
      textStyle: { fontFamily: 'Microsoft YaHei, sans-serif', color: '#72837f' },
      tooltip: { trigger: pie ? 'item' : 'axis', renderMode: 'richText', confine: true },
      legend: pie
        ? {
            orient: 'vertical',
            right: 0,
            top: 'middle',
            itemWidth: 9,
            itemHeight: 9,
            icon: 'circle',
            textStyle: { fontSize: 11, color: '#516461' },
            formatter: (name: string) => name + '   ' + rows.find((r) => r.name === name)?.value,
          }
        : { top: 2, right: 4, itemHeight: 8, itemWidth: 12 },
      ...(pie
        ? {}
        : {
            grid: { left: 40, right: 15, bottom: 30, top: 43 },
            xAxis: {
              type: 'category',
              boundaryGap: bar,
              axisTick: { show: false },
              axisLine: { show: false },
              data: rows.map((r) => String(r.day ?? r.date ?? r.name).replace(/^\d{4}-/, '')),
              axisLabel: { hideOverlap: true, fontSize: 11 },
            },
            yAxis: {
              type: 'value',
              scale: !bar,
              minInterval: 1,
              splitLine: { lineStyle: { type: 'dashed', color: '#e6ece9' } },
            },
          }),
      series: pie
        ? [
            {
              type: 'pie',
              radius: [narrow ? '38%' : '49%', narrow ? '59%' : '72%'],
              center: ['32%', '50%'],
              label: { show: false },
              itemStyle: { borderColor: 'white', borderWidth: 2, borderRadius: 4 },
              data: rows,
            },
          ]
        : series.map(([k, name], i) => ({
            name,
            type: bar ? 'bar' : 'line',
            barMaxWidth: 34,
            itemStyle: { borderRadius: [4, 4, 0, 0] },
            smooth: 0.26,
            showSymbol: rows.length < 10,
            symbolSize: 7,
            lineStyle: { width: 2.5 },
            areaStyle:
              !bar && !i
                ? {
                    color: new e.graphic.LinearGradient(0, 0, 0, 1, [
                      { offset: 0, color: '#13856b2f' },
                      { offset: 1, color: '#13856b01' },
                    ]),
                  }
                : undefined,
            data: rows.map((r) => r[k]),
          })),
    })
  }
  const obs = new ResizeObserver(resize)
  obs.observe(el)
  resize()
  return () => {
    obs.disconnect()
    chart.dispose()
  }
}
