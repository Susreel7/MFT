'use client';

import { useState } from 'react';
import { ActiveOrders } from '@/components/orders/active-orders';
import { OrderEntry } from '@/components/orders/order-entry';
import { SpreadBuilder } from '@/components/orders/spread-builder';
import { OrderHistory } from '@/components/orders/order-history';
import { ExecutionStats } from '@/components/orders/execution-stats';
import { cn } from '@/lib/utils';
import { ShoppingCart, Layers, History, BarChart3 } from 'lucide-react';

type ViewTab = 'entry' | 'spread' | 'history' | 'stats';

export default function OrdersPage() {
  const [viewTab, setViewTab] = useState<ViewTab>('entry');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handlePlaceOrder = async (order: any) => {
    setIsSubmitting(true);
    // Simulate order placement
    setTimeout(() => {
      setIsSubmitting(false);
      console.log('Order placed:', order);
    }, 1500);
  };

  const tabs = [
    { id: 'entry', label: 'Single Order', icon: ShoppingCart },
    { id: 'spread', label: 'Spread Builder', icon: Layers },
    { id: 'history', label: 'Order History', icon: History },
    { id: 'stats', label: 'Execution Stats', icon: BarChart3 },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div>
        <h1 className="text-2xl font-bold">Order Management</h1>
        <p className="text-muted-foreground">Place orders and manage executions</p>
      </div>

      {/* Active Orders */}
      <ActiveOrders
        onModify={(id) => console.log('Modify order:', id)}
        onCancel={(id) => console.log('Cancel order:', id)}
        onCancelRemaining={(id) => console.log('Cancel remaining:', id)}
      />

      {/* Tab Navigation */}
      <div className="flex items-center gap-2 border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setViewTab(tab.id as ViewTab)}
            className={cn(
              'flex items-center gap-2 px-4 py-2 border-b-2 transition-colors',
              viewTab === tab.id
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            )}
          >
            <tab.icon className="w-4 h-4" />
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {viewTab === 'entry' && (
          <>
            <OrderEntry onSubmit={handlePlaceOrder} isSubmitting={isSubmitting} />
            <div className="lg:col-span-2">
              <ExecutionStats />
            </div>
          </>
        )}

        {viewTab === 'spread' && (
          <>
            <SpreadBuilder onSubmit={(legs) => console.log('Spread order:', legs)} />
            <div className="lg:col-span-2">
              <ExecutionStats />
            </div>
          </>
        )}

        {viewTab === 'history' && (
          <div className="lg:col-span-3">
            <OrderHistory />
          </div>
        )}

        {viewTab === 'stats' && (
          <div className="lg:col-span-3">
            <ExecutionStats />
          </div>
        )}
      </div>
    </div>
  );
}
