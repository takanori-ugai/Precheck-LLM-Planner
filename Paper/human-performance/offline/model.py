"""Explicit symbolic scoring model. Not a VirtualHome emulator. Standard library only."""
import copy
import re

MAX_ACTIONS=40
ALLOWED=('WALK','GRAB','SWITCHON','SWITCHOFF','OPEN','CLOSE','PUT','PUTIN')
PATTERN=re.compile(r'\[([A-Z]+)\] <([^<>\n]+)> \((\d+)\)(?: <([^<>\n]+)> \((\d+)\))?')


def transition(state, line):
    """Return a NEW state or an error. A failed action never mutates its input."""
    s=copy.deepcopy(state)
    match=PATTERN.fullmatch(line.strip())
    if not match or match[1] not in ALLOWED: return None,'format'
    op,name,key,other_name,other=match.groups()
    if (op in ('PUT','PUTIN')) != (other is not None): return None,'arity'
    for k,n in [(key,name)]+([(other,other_name)] if other else []):
        if k not in s['objects'] or s['objects'][k]['name']!=n: return None,'object_id_or_name'
    obj=s['objects'][key]; held=s['held']; close=s['close_to']
    prop=obj['properties']; states=obj['states']
    if op=='WALK':
        if key in held: return None,'walking_to_held_object'
        s['agent_room']=obj['room']; s['close_to']=key
        for h in held: s['objects'][h]['room']=s['agent_room']
    elif op=='GRAB':
        if close!=key: return None,'not_close'
        if 'GRABBABLE' not in prop: return None,'not_grabbable'
        if key in held: return None,'already_held'
        if len(held)>=2: return None,'hands_full'
        for container in obj['inside']:
            parent=s['objects'][container]
            if 'CAN_OPEN' in parent['properties'] and 'OPEN' not in parent['states']:
                return None,'direct_container_not_open'
        held.append(key); obj['on']=[]; obj['inside']=[]; obj['room']=s['agent_room']
    elif op in ('SWITCHON','SWITCHOFF','OPEN','CLOSE'):
        if close!=key: return None,'not_close'
        required='HAS_SWITCH' if op.startswith('SWITCH') else 'CAN_OPEN'
        if required not in prop: return None,'unsupported_operation'
        old,new={'SWITCHON':('OFF','ON'),'SWITCHOFF':('ON','OFF'),
                 'OPEN':('CLOSED','OPEN'),'CLOSE':('OPEN','CLOSED')}[op]
        if old not in states: return None,'wrong_initial_state'
        obj['states']=[x for x in states if x not in (old,new)]+[new]
    else:
        if key not in held: return None,'not_held'
        if other==key or other in held: return None,'invalid_destination'
        if close!=other: return None,'not_close_to_destination'
        target=s['objects'][other]
        if op=='PUT' and 'SURFACES' not in target['properties']: return None,'not_surface'
        if op=='PUTIN':
            if 'CONTAINERS' not in target['properties']: return None,'not_container'
            if 'CAN_OPEN' in target['properties'] and 'OPEN' not in target['states']:
                return None,'destination_not_open'
        held.remove(key); obj['room']=target['room']
        obj['on']=[other] if op=='PUT' else []
        obj['inside']=[other] if op=='PUTIN' else []
    return s,None


def goal_satisfied(state,goals):
    for goal in goals:
        if 'id' in goal:
            obj=state['objects'].get(str(goal['id']))
            if obj is None or not set(goal['states']).issubset(obj['states']): return False
        else:
            obj=state['objects'].get(str(goal['from_id']))
            relation={'ON':'on','INSIDE':'inside'}.get(goal['relation_type'])
            if obj is None or relation is None or str(goal['to_id']) not in obj[relation]: return False
    return True


def score(initial,goals,lines):
    lines=[line.strip() for line in lines if line.strip()]
    actions=[line for line in lines if line!='End']
    state=copy.deepcopy(initial); trace=[]
    result=dict(symbolic_success=False,status='invalid_plan',submitted_actions=len(actions),
                valid_prefix_actions=0,first_error=None,goal_satisfied=False,trace=trace)
    if not lines or lines[-1]!='End' or lines.count('End')!=1:
        result['first_error']='exactly_one_final_End_required'; return result
    if len(actions)>MAX_ACTIONS:
        result['first_error']='over_40_actions'; return result
    for index,line in enumerate(actions,1):
        next_state,error=transition(state,line)
        trace.append(dict(index=index,action=line,error=error))
        if error:
            result.update(status='invalid_action',first_error=error,error_step=index,
                          goal_satisfied=goal_satisfied(state,goals))
            return result
        state=next_state; result['valid_prefix_actions']+=1
    result['goal_satisfied']=goal_satisfied(state,goals)
    result['symbolic_success']=result['goal_satisfied']
    result['status']='success' if result['symbolic_success'] else 'goal_unmet'
    result['final_state']=state
    return result
