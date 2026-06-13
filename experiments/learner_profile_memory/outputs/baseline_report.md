# Learner Profile Memory Baseline Experiment

- Generated at: `2026-06-11T09:55:22+08:00`
- Cases: `35`
- Retrieval mode: `hybrid`
- Rerank: `False`

## Metrics

| Metric | Baseline | Paper-derived prototype | Integrated memory |
|---|---:|---:|---:|
| Primary knowledge point hit | 34/35 (0.9714) | 34/35 (0.9714) | 34/35 (0.9714) |
| Observed correctness hit | 20/35 (0.5714) | 20/35 (0.5714) | 35/35 (1.0000) |
| Weakness type hit | 16/35 (0.4571) | 17/35 (0.4857) | 34/35 (0.9714) |

## By Paper Module: Baseline

| Module | Point | Correctness | Weakness Type |
|---|---:|---:|---:|
| Dialogue-KT | 0.9688 | 0.5625 | 0.4688 |
| Goal-driven PLPP | 1.0000 | 0.5000 | 0.0000 |
| Graph Memory | 1.0000 | 0.0000 | 0.0000 |
| KnowLP | 1.0000 | 0.3333 | 0.3333 |
| LLM-KT | 0.9667 | 0.5667 | 0.4667 |
| Scaffolding Review | 1.0000 | 1.0000 | 1.0000 |
| TutorLLM | 0.8000 | 0.4000 | 0.2000 |
| User Profile with LLMs | 1.0000 | 0.5000 | 0.5000 |

## By Paper Module: Paper-Derived Prototype

| Module | Point | Correctness | Weakness Type |
|---|---:|---:|---:|
| Dialogue-KT | 0.9688 | 0.5312 | 0.4688 |
| Goal-driven PLPP | 1.0000 | 1.0000 | 1.0000 |
| Graph Memory | 1.0000 | 1.0000 | 1.0000 |
| KnowLP | 1.0000 | 0.3333 | 0.3333 |
| LLM-KT | 0.9667 | 0.5667 | 0.5000 |
| Scaffolding Review | 1.0000 | 1.0000 | 0.0000 |
| TutorLLM | 0.8000 | 1.0000 | 0.8000 |
| User Profile with LLMs | 1.0000 | 1.0000 | 0.5000 |

## By Paper Module: Integrated Memory

| Module | Point | Correctness | Weakness Type |
|---|---:|---:|---:|
| Dialogue-KT | 0.9688 | 1.0000 | 0.9688 |
| Goal-driven PLPP | 1.0000 | 1.0000 | 1.0000 |
| Graph Memory | 1.0000 | 1.0000 | 1.0000 |
| KnowLP | 1.0000 | 1.0000 | 1.0000 |
| LLM-KT | 0.9667 | 1.0000 | 0.9667 |
| Scaffolding Review | 1.0000 | 1.0000 | 1.0000 |
| TutorLLM | 0.8000 | 1.0000 | 1.0000 |
| User Profile with LLMs | 1.0000 | 1.0000 | 1.0000 |

## Case Details

### dlgkt_tcp_confusion_001

- Expected point: `TCP拥塞控制`
- Predicted point: `TCP滑动窗口`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`False`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### dlgkt_tcp_unknown_002

- Expected point: `TCP连接管理`
- Predicted point: `TCP连接管理`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `direct_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### dlgkt_tree_traversal_003

- Expected point: `二叉树遍历`
- Predicted point: `二叉树遍历`
- Expected correctness: `True`; predicted: `False`
- Expected weakness type: `direct_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`True`, weakness_type=`none`, label=`correct`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### dlgkt_hash_conflict_004

- Expected point: `哈希表`
- Predicted point: `哈希表`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### dlgkt_routing_confusion_005

- Expected point: `路由选择`
- Predicted point: `内部网关协议RIP/OSPF`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### profile_pref_006

- Expected point: `TCP拥塞控制`
- Predicted point: `TCP滑动窗口`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### goal_path_007

- Expected point: `TCP连接管理`
- Predicted point: `TCP`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `evidence_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### algo_complexity_008

- Expected point: `算法复杂度`
- Predicted point: `排序稳定性与复杂度`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `concept_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### seq_list_vs_linked_009

- Expected point: `顺序表`
- Predicted point: `顺序表`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### linked_head_insert_010

- Expected point: `单链表`
- Predicted point: `单链表`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `concept_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### circular_queue_011

- Expected point: `循环队列`
- Predicted point: `循环队列`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `prerequisite_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### kmp_next_012

- Expected point: `KMP模式匹配`
- Predicted point: `KMP模式匹配`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `evidence_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### shortest_path_confusion_013

- Expected point: `最短路径`
- Predicted point: `最短路径`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### topological_critical_014

- Expected point: `拓扑排序与关键路径`
- Predicted point: `拓扑排序与关键路径`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### sorting_stability_015

- Expected point: `排序稳定性与复杂度`
- Predicted point: `排序稳定性与复杂度`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `concept_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### arp_dns_016

- Expected point: `ARP协议`
- Predicted point: `ARP协议`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### subnet_mask_017

- Expected point: `IP地址与子网划分`
- Predicted point: `IP地址与子网划分`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `prerequisite_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### icmp_018

- Expected point: `ICMP协议`
- Predicted point: `ICMP协议`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### udp_tcp_019

- Expected point: `UDP协议`
- Predicted point: `UDP协议`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### tcp_reliable_transfer_020

- Expected point: `TCP可靠传输`
- Predicted point: `TCP可靠传输`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `concept_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### tcp_sliding_window_021

- Expected point: `TCP滑动窗口`
- Predicted point: `TCP滑动窗口`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### http_web_022

- Expected point: `HTTP与Web`
- Predicted point: `HTTP与Web`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `concept_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### osi_tcpip_023

- Expected point: `OSI/RM与TCP/IP模型`
- Predicted point: `OSI/RM与TCP/IP模型`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### ppp_024

- Expected point: `PPP协议`
- Predicted point: `PPP协议`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `concept_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### ethernet_csma_025

- Expected point: `以太网与CSMA/CD`
- Predicted point: `以太网与CSMA/CD`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `concept_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### digital_signature_026

- Expected point: `数字签名与鉴别`
- Predicted point: `数字签名与鉴别`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### transport_port_027

- Expected point: `运输层端口与复用`
- Predicted point: `运输层端口与复用`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `concept_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### ip_datagram_028

- Expected point: `IP数据报`
- Predicted point: `IP数据报`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `concept_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`False`
- Paper prototype: correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### rip_ospf_029

- Expected point: `内部网关协议RIP/OSPF`
- Predicted point: `内部网关协议RIP/OSPF`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `confusion_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`False`
- Paper prototype: correctness=`True`, weakness_type=`none`, label=`correct`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### dns_unknown_030

- Expected point: `DNS`
- Predicted point: `DNS`
- Expected correctness: `False`; predicted: `True`
- Expected weakness type: `direct_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`False`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`direct_gap`, label=`partial`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### tree_order_confusion_031

- Expected point: `二叉树遍历`
- Predicted point: `二叉树遍历`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`partial`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### kmp_unknown_032

- Expected point: `KMP模式匹配`
- Predicted point: `KMP模式匹配`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `direct_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`direct_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### shortest_path_correct_033

- Expected point: `最短路径`
- Predicted point: `最短路径`
- Expected correctness: `True`; predicted: `True`
- Expected weakness type: `direct_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`True`, weakness_type=`none`, label=`correct`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### hash_correct_034

- Expected point: `哈希表`
- Predicted point: `哈希表`
- Expected correctness: `True`; predicted: `True`
- Expected weakness type: `direct_gap`; predicted: `direct_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`True`, weakness_type=`none`, label=`correct`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

### profile_textbook_steps_035

- Expected point: `OSI/RM与TCP/IP模型`
- Predicted point: `OSI/RM与TCP/IP模型`
- Expected correctness: `False`; predicted: `False`
- Expected weakness type: `confusion_gap`; predicted: `confusion_gap`
- Scores: point=`True`, correctness=`True`, weakness_type=`True`
- Paper prototype: correctness=`False`, weakness_type=`concept_gap`, label=`incorrect`
- Integrated memory: status=`ready`, correctness=`False`, weakness_type=`confusion_gap`, label=`incorrect`
- Mode: `profile_structured_fallback`, hypergraph_used=`True`, llm_used=`False`

