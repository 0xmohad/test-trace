import json
import pytest

CONTRACT = 'contracts/test_trace.py'
PROMPT = r'.*Assess test descriptions against scenarios.*'
S = [
    {'id': 'login', 'text': 'A valid user can log in successfully.'},
    {'id': 'lock', 'text': 'After five failures the account is locked.'},
    {'id': 'reset', 'text': 'A user can reset a forgotten password.'},
]
T = [
    {'id': 't1', 'text': 'A valid user can log in successfully.'},
    {'id': 't2', 'text': 'Test login with multiple attempts.'},
]

def raw(x):
    return json.dumps(x)

def matrix(scenarios=S, tests=T, labels=None):
    labels = labels or ['NOT_COVERED'] * (len(scenarios) * len(tests))
    cells = []
    for i, s in enumerate(scenarios):
        for j, t in enumerate(tests):
            label = labels[i * len(tests) + j]
            cells.append({'scenario_id': s['id'], 'test_id': t['id'], 'label': label,
                          'quote': t['text'][:20] if label == 'COVERED' else ''})
    return {'matrix': cells}

def mock(vm, result):
    vm.clear_mocks()
    vm.mock_llm(PROMPT, json.dumps(result))

def deploy(direct_deploy):
    return direct_deploy(CONTRACT, sdk_version='v0.2.16')

def test_basic_matrix_and_validator(direct_vm, direct_deploy):
    c = deploy(direct_deploy)
    assert c.get_count() == 0
    assert c.submit(raw(S), raw(T)) == '0'
    assert json.loads(c.get_record('0'))['status'] == 'PENDING'
    lead = matrix(labels=['COVERED','UNCLEAR','NOT_COVERED','NOT_COVERED','NOT_COVERED','UNCLEAR'])
    mock(direct_vm, lead)
    assert c.assess('0') == 'ASSESSED'
    record = json.loads(c.get_record('0'))
    assert record['scenario_results'] == [
        {'id':'login','status':'COVERED'}, {'id':'lock','status':'GAP'}, {'id':'reset','status':'REVIEW'}]
    assert record['matrix'] == lead['matrix'] and record['changes'] == []
    assert direct_vm.run_validator() is True
    other_quote = matrix(labels=['COVERED','UNCLEAR','NOT_COVERED','NOT_COVERED','NOT_COVERED','UNCLEAR'])
    other_quote['matrix'][0]['quote'] = T[0]['text'][2:18]
    mock(direct_vm, other_quote)
    assert direct_vm.run_validator() is True
    other_quote['matrix'][1]['label'] = 'NOT_COVERED'
    mock(direct_vm, other_quote)
    assert direct_vm.run_validator() is False
    assert direct_vm.run_validator(leader_error=Exception('failure')) is False
    with direct_vm.expect_revert('Record already assessed'):
        c.assess('0')

def test_revision_changes(direct_vm, direct_deploy):
    c = deploy(direct_deploy)
    c.submit(raw(S), raw(T))
    with direct_vm.expect_revert('Assess this record'):
        c.revise('0', raw(S), raw(T))
    mock(direct_vm, matrix(labels=['NOT_COVERED'] * 6))
    c.assess('0')
    with direct_vm.expect_revert('Inputs have not changed'):
        c.revise('0', raw(S), raw(T))
    new_s = [S[0], dict(S[1], text='After three failures the account is locked.'),
             {'id':'logout','text':'A user can log out successfully.'}]
    assert c.revise('0', raw(new_s), raw(T)) == '1'
    assert json.loads(c.get_record('0'))['child'] == '1'
    with direct_vm.expect_revert('already revised'):
        c.revise('0', raw(new_s), raw(T))
    mock(direct_vm, matrix(new_s, T, ['COVERED', 'NOT_COVERED', 'UNCLEAR', 'NOT_COVERED', 'NOT_COVERED', 'NOT_COVERED']))
    c.assess('1')
    r = json.loads(c.get_record('1'))
    assert r['parent'] == '0' and r['revision'] == 1
    assert r['changes'] == [
        {'id':'login','scenario_change':'UNCHANGED','before':'GAP','after':'COVERED'},
        {'id':'lock','scenario_change':'TEXT_CHANGED','before':'GAP','after':'REVIEW'},
        {'id':'reset','scenario_change':'REMOVED','before':'GAP','after':''},
        {'id':'logout','scenario_change':'ADDED','before':'','after':'GAP'}]

def test_owner_and_unknown(direct_vm, direct_deploy):
    c = deploy(direct_deploy)
    from genlayer import Address
    c.submit(raw(S), raw(T))
    with direct_vm.expect_revert('Unknown record'):
        c.get_record('42')
    with direct_vm.expect_revert('Unknown record'):
        c.assess('42')
    with direct_vm.expect_revert('Unknown record'):
        c.revise('42', raw(S), raw(T))
    with direct_vm.prank(Address('0x' + 'b'*40)):
        with direct_vm.expect_revert('Only the submitter can assess'):
            c.assess('0')
        with direct_vm.expect_revert('Only the submitter can revise'):
            c.revise('0', raw(S), raw(T))
    assert json.loads(c.get_record('0'))['status'] == 'PENDING'

@pytest.mark.parametrize('bad', [
    'no json', '{}', '[]', json.dumps([{'id':'a','text':'short'}]),
    json.dumps([{'id':'a','text':'Long enough', 'extra':'x'}]),
    json.dumps([{'id':'a b','text':'Long enough'}]),
    json.dumps([{'id':'a','text':'Long enough'}]*2),
    json.dumps([{'id':str(i),'text':'Long enough'} for i in range(5)]),
    json.dumps([{'id':'a','text':42}]),
    json.dumps([{'id':'a','text':'a'*801}]),
])
def test_bad_input(direct_vm, direct_deploy, bad):
    c = deploy(direct_deploy)
    with direct_vm.expect_revert():
        c.submit(bad, raw(T))
    with direct_vm.expect_revert():
        c.submit(raw(S), bad)
    assert c.get_count() == 0

@pytest.mark.parametrize('mutation', ['empty', 'missing', 'duplicate', 'order', 'extra', 'bad_label', 'invented_quote', 'missing_quote', 'quote_on_gap'])
def test_invalid_response_rolls_back(direct_vm, direct_deploy, mutation):
    c = deploy(direct_deploy)
    c.submit(raw(S), raw(T))
    v = matrix(labels=['COVERED'] + ['NOT_COVERED']*5)
    m = v['matrix']
    if mutation == 'empty': v = {}
    if mutation == 'missing': m.pop()
    if mutation == 'duplicate': m[1] = m[0].copy()
    if mutation == 'order': m[0], m[1] = m[1], m[0]
    if mutation == 'extra': m[0]['unexpected'] = 'x'
    if mutation == 'bad_label': m[0]['label'] = 'MAYBE'
    if mutation == 'invented_quote': m[0]['quote'] = 'this text is invented'
    if mutation == 'missing_quote': m[0]['quote'] = ''
    if mutation == 'quote_on_gap': m[1]['quote'] = 'Test login'
    mock(direct_vm, v)
    with direct_vm.expect_revert('Invalid or ungrounded'):
        c.assess('0')
    assert json.loads(c.get_record('0'))['status'] == 'PENDING'

def test_max_matrix(direct_vm, direct_deploy):
    c = deploy(direct_deploy)
    scenarios = [{'id':f's{i}', 'text':f'Scenario number {i} is described here.'} for i in range(4)]
    tests = [{'id':f't{i}', 'text':f'Test number {i} is described here.'} for i in range(4)]
    c.submit(raw(scenarios), raw(tests))
    response = matrix(scenarios, tests, ['NOT_COVERED'] * 16)
    mock(direct_vm, response)
    c.assess('0')
    assert len(json.loads(c.get_record('0'))['matrix']) == 16
    assert direct_vm.run_validator() is True

def test_revision_limit(direct_vm, direct_deploy):
    c = deploy(direct_deploy)
    c.submit(raw(S[:1]), raw(T[:1]))
    for i in range(4):
        tests = [{'id':'t1', 'text':f'Test login attempt number {i}.'}] if i else T[:1]
        mock(direct_vm, matrix(S[:1], tests, ['NOT_COVERED']))
        c.assess(str(i))
        if i < 3:
            next_t = [{'id':'t1', 'text':f'Test login attempt number {i+1}.'}]
            assert c.revise(str(i), raw(S[:1]), raw(next_t)) == str(i+1)
        else:
            with direct_vm.expect_revert('Revision limit reached'):
                c.revise(str(i), raw(S[:1]), raw(T[:1]))

@pytest.mark.parametrize(('a','b','expected'), [
    ('COVERED','COVERED','COVERED'), ('COVERED','NOT_COVERED','COVERED'),
    ('COVERED','UNCLEAR','COVERED'), ('NOT_COVERED','COVERED','COVERED'),
    ('NOT_COVERED','NOT_COVERED','GAP'), ('NOT_COVERED','UNCLEAR','REVIEW'),
    ('UNCLEAR','COVERED','COVERED'), ('UNCLEAR','NOT_COVERED','REVIEW'),
    ('UNCLEAR','UNCLEAR','REVIEW'),
])
def test_scenario_aggregation(direct_vm, direct_deploy, a, b, expected):
    c = deploy(direct_deploy)
    c.submit(raw(S[:1]), raw(T))
    mock(direct_vm, matrix(S[:1], T, [a, b]))
    c.assess('0')
    assert json.loads(c.get_record('0'))['scenario_results'][0]['status'] == expected

@pytest.mark.parametrize('mutation', ['missing','duplicate','invented_quote','bad_label','not_json'])
def test_validator_rejects_invalid_leader(direct_vm, direct_deploy, mutation):
    c = deploy(direct_deploy)
    c.submit(raw(S), raw(T))
    response = matrix(labels=['COVERED'] + ['NOT_COVERED']*5)
    mock(direct_vm, response)
    c.assess('0')
    if mutation == 'missing': response['matrix'].pop()
    if mutation == 'duplicate': response['matrix'][1] = response['matrix'][0].copy()
    if mutation == 'invented_quote': response['matrix'][0]['quote'] = 'fabricated content'
    if mutation == 'bad_label': response['matrix'][0]['label'] = 'MAYBE'
    data = 'bad json' if mutation == 'not_json' else json.dumps(response)
    assert direct_vm.run_validator(leader_result=data) is False
